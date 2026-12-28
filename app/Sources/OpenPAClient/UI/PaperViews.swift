import AppKit
import OpenPACore
import SwiftUI

/// The bottom edge of a torn receipt.
public struct TornPaper: Shape {
    public var tooth: CGFloat = 7
    public init(tooth: CGFloat = 7) { self.tooth = tooth }

    public func path(in r: CGRect) -> Path {
        let n = max(1, Int((r.width / (tooth * 1.6)).rounded()))
        let w = r.width / CGFloat(n), low = r.maxY, high = r.maxY - tooth * 0.7
        var p = Path()
        p.move(to: CGPoint(x: r.minX, y: r.minY))
        p.addLine(to: CGPoint(x: r.maxX, y: r.minY))
        p.addLine(to: CGPoint(x: r.maxX, y: high))
        for i in stride(from: n, to: 0, by: -1) {
            let x = r.minX + CGFloat(i) * w
            p.addLine(to: CGPoint(x: x - w / 2, y: low))
            p.addLine(to: CGPoint(x: x - w, y: high))
        }
        p.closeSubpath()
        return p
    }
}

extension View {
    /// Warm paper with a torn bottom edge and dark ink, in light and dark.
    public func paperSheet() -> some View {
        foregroundStyle(Theme.Paper.ink)
            .environment(\.colorScheme, .light)  // what is printed on it; the paper itself follows the system
            .background(TornPaper().fill(Theme.Paper.sheet)
                .shadow(color: .black.opacity(0.28), radius: 9, y: 4))
    }
}

public struct PaperRule: View {
    public init() {}
    public var body: some View {
        Line().stroke(Theme.Paper.rule, style: StrokeStyle(lineWidth: 1, dash: [3, 3])).frame(height: 1).accessibilityHidden(true)
    }
    struct Line: Shape {
        func path(in r: CGRect) -> Path {
            var p = Path()
            p.move(to: CGPoint(x: r.minX, y: r.midY))
            p.addLine(to: CGPoint(x: r.maxX, y: r.midY))
            return p
        }
    }
}

/// Scrolling text that fades out at the bottom, so it never looks complete
/// when it isn't. The last line can still be scrolled clear of the fade.
public struct FadingScroll<Content: View>: View {
    let height: CGFloat
    let content: Content
    static var fade: CGFloat { 26 }

    public init(height: CGFloat, @ViewBuilder content: () -> Content) {
        self.height = height
        self.content = content()
    }

    public var body: some View {
        ScrollView { content.padding(.bottom, Self.fade) }
            .frame(height: height)
            .mask(VStack(spacing: 0) {
                Color.black
                LinearGradient(colors: [.black, .clear], startPoint: .top, endPoint: .bottom).frame(height: Self.fade)
            })
    }
}

/// A button printed on the paper. `strong`: the one to press, in yellow.
public struct PaperButton: ButtonStyle {
    public var strong: Bool
    public init(strong: Bool = false) { self.strong = strong }
    @Environment(\.isEnabled) private var enabled

    public func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(Theme.Typography.headline)
            .lineLimit(1)
            .fixedSize()
            .foregroundStyle(Theme.Paper.ink)
            .padding(.horizontal, 12)
            .frame(minHeight: 28)
            .background(RoundedRectangle(cornerRadius: 5).fill(strong ? Theme.Paper.mark : .clear))
            .overlay(RoundedRectangle(cornerRadius: 5).strokeBorder(Theme.Paper.ink, lineWidth: strong ? 1.5 : 1))
            .opacity(enabled ? (configuration.isPressed ? 0.65 : 1) : 0.4)
            .contentShape(Rectangle())
    }
}

/// The question before something that can't be undone: the exact action, where,
/// and with what words. Two buttons; a spoken yes does not count.
public struct ConfirmCard: View {
    let ask: BuddyModel.ConfirmAsk
    let remaining: Double
    var hovering = false
    var armed = true
    var note: String?
    var onApprove: (BuddyModel.ConfirmSource) -> Void
    var onCancel: (BuddyModel.ConfirmSource) -> Void

    public init(ask: BuddyModel.ConfirmAsk, remaining: Double, hovering: Bool = false, armed: Bool = true, note: String? = nil,
                onApprove: @escaping (BuddyModel.ConfirmSource) -> Void, onCancel: @escaping (BuddyModel.ConfirmSource) -> Void) {
        self.ask = ask
        self.remaining = remaining
        self.hovering = hovering
        self.armed = armed
        self.note = note
        self.onApprove = onApprove
        self.onCancel = onCancel
    }

    static func title(_ a: BuddyModel.ConfirmAsk) -> String { a.cantBeUndone ? Words.say("approve.final", "This can't be undone") : Words.say("approve.ok", "Is this OK?") }

    static func spoken(_ a: BuddyModel.ConfirmAsk, seconds: Int) -> String {
        var s = "\(Words.say("pill.title", "Open PA asks")). \(title(a)). \(a.action)."
        if !a.target.isEmpty { s += " \(Words.say("approve.where", "Where")): \(a.target)." }
        if !a.content.isEmpty { s += " \(Words.say("approve.text", "Text")): \(a.content)." }
        return s + " " + Words.say("approve.countdown", "No answer in \(seconds) seconds means no.", ["s": "\(seconds)"])
    }

    /// Long text scrolls, so all of it can be read; nothing is cut away.
    static func scrolls(_ text: String) -> Bool {
        text.count > 220 || text.split(separator: "\n", omittingEmptySubsequences: false).count > 5
    }

    public var body: some View {
        let secs = Int(remaining.rounded(.up))
        VStack(alignment: .leading, spacing: 10) {
            Text(Self.title(ask)).font(Theme.Typography.title)
                .padding(.horizontal, 6).padding(.vertical, 2)
                .background(ask.cantBeUndone ? Theme.Paper.mark : .clear)
                .padding(.horizontal, -6)
                .accessibilityAddTraits(.isHeader)
            row(Words.say("approve.action", "Action"), ask.action)
            if !ask.target.isEmpty { row(Words.say("approve.where", "Where"), ask.target) }
            if !ask.content.isEmpty { row(Words.say("approve.text", "Text"), ask.content) }
            PaperRule()
            if let note { Text(note).font(Theme.Typography.callout.weight(.semibold)).foregroundStyle(Theme.Paper.stamp) }
            // The longer languages get a line of their own for the countdown.
            if !Words.isEnglish { countdown(secs) }
            HStack(spacing: 8) {
                if Words.isEnglish { countdown(secs) }
                Spacer(minLength: 8)
                Button(Words.say("pill.cancel", "Cancel")) { onCancel(ConfirmPill.buttonSource()) }
                    .buttonStyle(PaperButton())
                    .keyboardShortcut(.cancelAction)
                // No Return shortcut, as on the pill.
                Button(Words.say("approve.do", "Do it")) { onApprove(ConfirmPill.buttonSource()) }
                    .buttonStyle(PaperButton(strong: true))
                    .opacity(armed ? 1 : 0.45)
            }
        }
        .padding(16).padding(.bottom, 6)
        .frame(width: 360, alignment: .leading)
        .fixedSize(horizontal: false, vertical: true)
        .paperSheet()
        .accessibilityElement(children: .contain)
        .accessibilityLabel(Self.spoken(ask, seconds: secs))
        .accessibilityAction(named: Words.say("pill.cancel", "Cancel")) { onCancel(.accessibility) }
        .accessibilityAction(named: Words.say("approve.do", "Do it")) { onApprove(.accessibility) }
    }

    private func countdown(_ secs: Int) -> some View {
        Text(hovering ? Words.say("approve.waiting", "Waiting for you")
            : Words.say("approve.countdown", "No answer in \(secs) s means no", ["s": "\(secs)"]))
            .font(Theme.Typography.callout.monospacedDigit()).foregroundStyle(Theme.Paper.ink2)
    }

    @ViewBuilder private func row(_ name: String, _ text: String) -> some View {
        HStack(alignment: Self.scrolls(text) ? .top : .firstTextBaseline, spacing: 10) {
            Text(name).font(Theme.Typography.callout).foregroundStyle(Theme.Paper.ink2).frame(width: Words.isEnglish ? 44 : 60, alignment: .leading)
            if Self.scrolls(text) {
                FadingScroll(height: 118) { words(text) }
            } else {
                words(text)
            }
        }
    }

    private func words(_ text: String) -> some View {
        Text(text).font(Theme.Typography.headline).fixedSize(horizontal: false, vertical: true)
            .frame(maxWidth: .infinity, alignment: .leading)
    }
}
