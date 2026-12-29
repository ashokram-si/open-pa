import OpenPAClient
import OpenPACore
import SwiftUI

/// The first page: our own demo, before any choice. The app starts its brain
/// with no key; it makes a sample folder, tidies it and undoes it, and shows
/// the same receipt a real task gets (`AppState.runFirstLook`).
extension OnboardingView {
    /// The demo can run now: in its own keyless session, or in the open one
    /// when onboarding is run again.
    var demoOffered: Bool {
        guard state.firstLookState == .idle else { return false }
        return state.firstLookAvailable || state.receipts.canStartDemo
    }

    var demoPrimaryTitle: String {
        if state.firstLookState == .running { return L("Working") }
        return demoOffered ? L("Tidy and undo") : L("Continue")
    }

    func startSampleDemo() {
        if state.firstLookAvailable { state.runFirstLook() } else { state.receipts.startDemo() }
    }

    static let demoPlan = ["Make a sample folder with mixed files", "Sort the files into folders", "Undo it all"]

    @ViewBuilder var demoStep: some View {
        HStack(alignment: .top, spacing: 24) {
            VStack(alignment: .leading, spacing: 14) {
                if state.firstLookLines.isEmpty {
                    ForEach(Array(Self.demoPlan.enumerated()), id: \.offset) { i, text in
                        demoLine(text) { Text("\(i + 1)").font(.system(.callout, weight: .bold)).monospacedDigit().foregroundStyle(OB.ink) }
                    }
                } else {
                    ForEach(Array(state.firstLookLines.enumerated()), id: \.offset) { _, text in
                        demoLine(text) { Image(systemName: "checkmark").font(.system(size: 11, weight: .bold)).foregroundStyle(OB.ok) }
                            .transition(.opacity)
                    }
                }
                demoOutcome
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .animation(reduceMotion ? nil : Theme.Motion.snappy, value: state.firstLookLines)
            if case .done = state.firstLookState, state.receipts.receipt != nil {
                ReceiptCard(model: state.receipts, fits: 4).frame(width: 316)  // the stamp stays on the page
            }
        }
        .padding(.top, 12)
        .onChange(of: state.firstLookLines) { _, lines in
            if let last = lines.last { AccessibilityNotification.Announcement(last).post() }
        }
        .onDisappear { if !isStatic { state.cancelFirstLook("Stopped before it finished.") } }
    }

    func demoLine<Lead: View>(_ text: String, @ViewBuilder lead: () -> Lead) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 12) {
            lead().frame(width: 24, height: 24).background(Circle().fill(OB.card)).accessibilityHidden(true)
            Text(Words.screen(text)).font(.system(.title3)).foregroundStyle(OB.ink).fixedSize(horizontal: false, vertical: true)
                .obLabel(text)
        }
    }

    @ViewBuilder var demoOutcome: some View {
        switch state.firstLookState {
        case .idle:
            Text(demoOffered ? L("It uses its own folder and removes it at the end. Your files are not touched. Nothing is sent to an AI service.")
                             : L("The demo needs Open PA to start its own brain. You can go on without it."))
                .font(.callout).foregroundStyle(OB.ink2).fixedSize(horizontal: false, vertical: true)
        case .running:
            HStack(spacing: 8) {
                if !isStatic, !reduceMotion { ProgressView().controlSize(.small) }
                if state.firstLookLines.isEmpty { Text(Words.screen(state.brainNote ?? "Starting Open PA on this Mac")).font(.callout).foregroundStyle(OB.ink2) }
            }
        case .done:
            Text("That is how every task ends: a receipt that says what changed, and a way back when a change can be undone.")
                .font(.callout).foregroundStyle(OB.ink2).fixedSize(horizontal: false, vertical: true)
        case .failed(let why):
            Label(Words.screen(why), systemImage: "exclamationmark.triangle.fill").font(.callout).foregroundStyle(OB.ink)
                .fixedSize(horizontal: false, vertical: true).obLabel(why)
            if state.firstLookAvailable {
                Button("Try again") { startSampleDemo() }
                    .buttonStyle(OBTextButton(accent: true))
                    .obControl("Try the demo again", hint: "Uses a new sample folder")
            }
        }
    }
}
