import OpenPAClient
import OpenPACore
import SwiftUI

/// Menu-bar popover: ask, pick a mode, watch the steps. Width 360.
struct PopoverView: View {
    @ObservedObject var state: AppState
    var openSettings: () -> Void = {}
    var openHistory: () -> Void = {}
    var openOverview: () -> Void = {}
    var openShortcuts: () -> Void = {}
    /// Settings, on the Models page.
    var openModels: () -> Void = {}
    /// The tallest the box may be on the screen it opens on
    /// (`CommandBox.maxHeight`); nil for previews and `--shot` renders.
    var maximumHeight: CGFloat?
    @ViewState private var activityHeight: CGFloat = 0
    @FocusState var askFocused: Bool

    /// The controller for the popover or the floating window. AppKit places
    /// the popover from the view's size when the controller is attached, so
    /// the measured size is set first: a size that changed after placing
    /// pushed the box past the screen edge or under the menu bar (#854, #1007).
    func makeController() -> NSHostingController<PopoverView> {
        let host = NSHostingController(rootView: self)
        host.sizingOptions = [.preferredContentSize]
        host.view.setFrameSize(host.preferredContentSize)
        return host
    }

    var body: some View { screen.environment(\.locale, Words.screens) }

    @ViewBuilder private var screen: some View {
        VStack(spacing: 0) {
            header.padding(.horizontal, 14).padding(.top, 12).padding(.bottom, 10)
            if let note = state.brainNote, state.status != .connected {
                brainProblem(note).padding(.horizontal, 14).padding(.bottom, 10)
            }
            if state.status == .connected {
                sending.padding(.horizontal, 14).padding(.bottom, 10)
            }
            if state.usesOwnBrain, let next = AIList.next(state.ai.list, keySaved: state.keyIsSaved) {
                AINextCard(state: state, next: next, openSettings: openModels).padding(.horizontal, 14).padding(.bottom, 10)
            }
            activeAI.padding(.horizontal, 14).padding(.bottom, 8)
            askField.padding(.horizontal, 14)
            if let h = state.heard { HeardRow(state: state, heard: h).padding(.horizontal, 14).padding(.top, 6) }
            talkHint.padding(.horizontal, 14).padding(.top, 6)
            if state.wakeListening { WakeRow(state: state).padding(.horizontal, 14).padding(.top, 6) }
            if let note = state.talkMovedNote ?? state.shortcutNote {
                shortcutNotice(note, dismissable: state.talkMovedNote != nil).padding(.horizontal, 14).padding(.top, 6)
            }
            if let found = state.newVersion {
                newVersionNotice(found).padding(.horizontal, 14).padding(.top, 6)
            }
            if let note = state.updateNote {
                updateNotice(note).padding(.horizontal, 14).padding(.top, 6)
            }
            mode.padding(.horizontal, 14).padding(.top, 10).padding(.bottom, 12)
            if maximumHeight != nil {
                // Its natural height until the screen runs out; then only the
                // answer, the steps and Recent scroll, and the controls stay.
                ScrollView {
                    activity.onGeometryChange(for: CGFloat.self, of: { $0.size.height }) { activityHeight = $0 }
                }
                .frame(idealHeight: activityHeight, maxHeight: activityHeight)
                .scrollBounceBehavior(.basedOnSize)
            } else {
                activity
            }
            Divider().overlay(P.hairline)
            footer.padding(.horizontal, 14).padding(.vertical, 9)
        }
        .frame(width: 360)
        .frame(maxHeight: maximumHeight)
        .fixedSize(horizontal: false, vertical: true)
        .background(P.surface.opacity(Theme.Accessibility.reduceTransparency ? 1 : 0))
        // Typing goes to the ask field when the box opens, not to a button
        // (a space pressed the gear); CommandBoxFocus does it in AppKit too.
        .defaultFocus($askFocused, true)
        .onAppear { askFocused = true }
    }

    private var activity: some View {
        VStack(spacing: 0) {
            if let l = state.loginAsk {
                Divider().overlay(P.hairline)
                LoginCard(state: state, ask: l) { state.settingsPane = .logins; openSettings() }.padding(14)
            }
            if state.taskPaused {
                Divider().overlay(P.hairline)
                PausedCard(state: state).padding(14)
            }
            if let a = state.answer {
                Divider().overlay(P.hairline)
                answerCard(a).padding(14)
            }
            if let t = state.current {
                Divider().overlay(P.hairline)
                now(t).padding(14)
            }
            ReceiptSection(model: state.receipts)
            if let plan = state.routineOffer {
                Divider().overlay(P.hairline)
                RoutineOffer(state: state, plan: plan).padding(14)
            }
            Divider().overlay(P.hairline)
            recent.padding(14)
        }
    }

    var statusText: (String, Color) {
        switch state.status {
        case .off: return (L("Not connected"), P.ink3)
        case .connecting: return (L("Connecting"), P.hold)
        case .unreachable: return (L("Not reachable"), P.cutaway)
        case .connected:
            let s = state.menuBarActivity.displayLabel
            return s == .idle ? (L("Ready"), P.landed) : (s.word, s.dot)
        }
    }

    /// Why the brain is not there, in plain words, with a retry.
    func brainProblem(_ note: String) -> some View {
        let failed: Bool = { if case .unreachable = state.status { return true }; return false }()
        return HStack(alignment: .top, spacing: 8) {
            if failed {
                Image(systemName: "exclamationmark.triangle.fill").font(.system(size: 11)).foregroundStyle(P.cutaway)
            } else {
                ProgressView().controlSize(.mini)
            }
            Text(note).font(T.callout).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
                .textSelection(.enabled)
            Spacer(minLength: 0)
            if failed { Button("Retry") { state.connect() }.buttonStyle(LinkButton()) }
        }
        .accessibilityElement(children: .combine)
    }

    /// What streams, and to whom, while connected.
    var sending: some View {
        HStack(spacing: 6) {
            Circle().fill(P.canopy).frame(width: 6, height: 6)
            VStack(alignment: .leading, spacing: 2) {
                Text(state.sendingText).font(T.callout).foregroundStyle(P.ink2).lineLimit(2)
                if let remote = state.connectedRemoteNote {
                    Text(remote).font(T.callout).foregroundStyle(P.ink).lineLimit(2)
                }
            }
            Spacer(minLength: 0)
        }
        .accessibilityElement(children: .combine)
    }

    var header: some View {
        HStack(spacing: 8) {
            MarkView(size: 16)
            Text("Open PA").font(T.headline).foregroundStyle(P.ink)
            Spacer()
            HStack(spacing: 5) {
                Circle().fill(statusText.1).frame(width: 6, height: 6)
                Text(statusText.0).font(T.caption).foregroundStyle(P.ink2)
            }
            .accessibilityElement(children: .combine)
            Button(action: openSettings) {
                Image(systemName: "gearshape").font(.system(size: 13)).foregroundStyle(P.ink2).frame(width: 24, height: 24)
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Settings")
        }
    }

    /// Which AI answers, always on screen: its company, or that it runs here.
    var activeAI: some View {
        Button(action: openModels) {
            HStack(spacing: 5) {
                Image(systemName: state.ai.active.map { $0.leaves_computer ? "cloud" : "desktopcomputer" } ?? "questionmark.circle")
                    .font(.system(size: 10))
                Text("AI: \(state.usesOwnBrain ? state.ai.activeLine : "chosen by the other brain")").font(T.caption).lineLimit(1)
                Spacer(minLength: 0)
                if let r = state.ai.active, let left = AIList.requestsLeft(r) { Text("\(left) left today").font(T.caption) }
            }
            .foregroundStyle(P.ink2).contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .obControl(L("AI in use: \(state.usesOwnBrain ? state.ai.activeLine : "chosen by the other brain")"), hint: L("Opens Settings, Models"))
    }

    var askField: some View {
        HStack(spacing: 8) {
            Button { state.listening ? state.stopListening() : state.startListening() } label: {
                ZStack {
                    Circle().fill(state.listening ? P.canopyFill : Color.clear)
                    Circle().stroke(state.listening ? Color.clear : P.canopy, lineWidth: 1.2)
                    Image(systemName: "mic.fill").font(.system(size: 11, weight: .semibold))
                        .foregroundStyle(state.listening ? P.onCanopy : P.canopy)
                }
                .frame(width: 28, height: 28)
            }
            .buttonStyle(.plain)
            .accessibilityLabel(state.listening ? "Stop listening" : "Talk")
            .help("Talk: hold \(state.companion.talk.display)")
            TextField("Ask Open PA to do something", text: $state.draft)
                .textFieldStyle(.plain)
                .font(T.body)
                .foregroundStyle(P.ink)
                .focused($askFocused)
                .onSubmit { state.ask(state.draft) }
        }
        .padding(.leading, 6)
        .padding(.trailing, 8)
        .frame(height: 40)
        .background(RoundedRectangle(cornerRadius: Theme.Radius.field).fill(P.surfaceSunken))
        .overlay(RoundedRectangle(cornerRadius: Theme.Radius.field).stroke(askFocused ? P.canopy.opacity(0.6) : P.hairline, lineWidth: askFocused ? 1.5 : 0.5))
    }

    /// The talk shortcut, in words, right under the field (users asked for a
    /// shortcut that already existed), plus the instant commands.
    var talkHint: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 6) {
                HStack(spacing: 6) {
                    Text("Hold").font(T.caption).foregroundStyle(P.ink2)
                    Keycap(text: state.companion.talk.display)
                    Text("to talk from any app").font(T.caption).foregroundStyle(P.ink2)
                }
                .accessibilityElement(children: .combine)
                .accessibilityLabel("Talk shortcut: hold \(state.companion.talk.words), from any app")
                Spacer(minLength: 4)
                Button("What can I say?") { state.showsExamples.toggle() }.buttonStyle(LinkButton())
                    .accessibilityValue(state.showsExamples ? "Shown" : "Hidden")
            }
            if state.showsExamples { SayExamples() }
        }
    }

    /// Under the talk hint: the shortcut was changed for this Mac, or the
    /// chosen one is held by macOS or another app (also in Settings > Shortcuts).
    func shortcutNotice(_ note: String, dismissable: Bool) -> some View {
        HStack(alignment: .top, spacing: 6) {
            Image(systemName: "keyboard").font(.system(size: 10)).foregroundStyle(P.hold)
            Text(note).font(T.caption).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 0)
            if dismissable {
                Button("OK") { state.talkMovedNote = nil }.buttonStyle(LinkButton())
            } else {
                Button("Change") { openShortcuts() }.buttonStyle(LinkButton())
            }
        }
    }

    /// There is a newer version: its page, and nothing else.
    func newVersionNotice(_ found: NewVersion) -> some View {
        HStack(alignment: .top, spacing: 6) {
            Image(systemName: "sparkles").font(.system(size: 10)).foregroundStyle(P.sky)
            Text("Open PA \(found.version) is out.").font(T.caption).foregroundStyle(P.ink2)
            Spacer(minLength: 0)
            Link("See what's new", destination: found.page).font(T.caption)
            Button("Later") { state.newVersionLater() }.buttonStyle(LinkButton())
        }
        .accessibilityElement(children: .contain)
    }

    /// The opt-in daily check found a newer release: it only tells, the user downloads.
    func updateNotice(_ note: String) -> some View {
        HStack(alignment: .top, spacing: 6) {
            Image(systemName: "arrow.down.circle").font(.system(size: 10)).foregroundStyle(P.sky)
            Text(note).font(T.caption).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 0)
            Button("Download…") { state.openUpdate() }.buttonStyle(LinkButton())
            Button("Later") { state.updateNote = nil }.buttonStyle(LinkButton())
        }
        .accessibilityElement(children: .contain)
    }

    /// Live: always-on voice + screen session (README: Live mode).
    var liveToggle: some View {
        HStack(spacing: 8) {
            Circle().fill(state.live ? P.canopy : P.ink3).frame(width: 6, height: 6)
            VStack(alignment: .leading, spacing: 1) {
                Text("Live").font(T.label).foregroundStyle(P.ink)
                if !state.live, let error = state.liveError {
                    // Why Live did not start or stopped (a missing key, a dead proxy, a closed session), kept after it switched off.
                    Text(error).font(T.caption).foregroundStyle(P.cutaway)
                        .fixedSize(horizontal: false, vertical: true).textSelection(.enabled)
                } else {
                    Text(state.live ? (state.liveDetail ?? "Listening and watching") : L("Talk while it watches and acts"))
                        .font(T.caption).foregroundStyle(P.ink2).lineLimit(1)
                }
            }
            Spacer()
            Toggle("", isOn: Binding(get: { state.live }, set: { state.setLive($0) }))
                .toggleStyle(.switch).controlSize(.small).labelsHidden()
                .accessibilityLabel("Live mode")
        }
    }

    var mode: some View {
        VStack(alignment: .leading, spacing: 7) {
            liveToggle.padding(.bottom, 3)
            ModeSegments(mode: state.modePick, driveAllowed: state.driveConsent)
            Text(state.mode.note).font(T.callout).foregroundStyle(P.ink2)
                .animation(Theme.Motion.snappy, value: state.mode)
        }
    }

    /// The latest answer in words: copy it, or type it into the field you were in.
    func answerCard(_ text: String) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            SectionHeader(text: state.answerIsProblem ? L("What happened") : L("Answer"),
                          trailing: AnyView(Button("Dismiss") { state.answer = nil }.buttonStyle(LinkButton())))
            Text(text).font(T.body).foregroundStyle(P.ink).textSelection(.enabled)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)
            HStack(spacing: 8) {
                Button("Copy") { state.copyAnswer() }.buttonStyle(SecondaryButton())
                if !state.answerIsProblem {  // an error is for reading, never for typing into an app
                    Button("Insert") { state.insertAnswer() }.buttonStyle(SecondaryButton())
                        .help("Types the answer into the field you were in, through the safety checks, in the current mode.")
                } else {
                    Button("Copy a report") { state.copyReport() }.buttonStyle(SecondaryButton())
                        .help(DiagnosticReport.contents)
                }
                Spacer()
                if let note = state.answerNote { Text(note).font(T.caption).foregroundStyle(P.ink2) }
            }
        }
        .padding(10)
        .background(RoundedRectangle(cornerRadius: Theme.Radius.card).fill(P.surfaceSunken))
    }

    func now(_ t: TaskRecord) -> some View {
        TimelineView(.periodic(from: .now, by: 0.25)) { ctx in
            VStack(alignment: .leading, spacing: 8) {
                SectionHeader(text: L("Now"))
                VStack(alignment: .leading, spacing: 0) {
                    HStack {
                        Text(t.title).font(T.headline).foregroundStyle(P.ink).lineLimit(1)
                        Spacer()
                        Text(elapsed(t.duration)).font(T.mono.monospacedDigit()).foregroundStyle(P.ink2)
                        Button { state.stop() } label: {
                            HStack(spacing: 4) {
                                RoundedRectangle(cornerRadius: 1.5).fill(P.cutaway).frame(width: 7, height: 7)
                                Text("Stop").font(T.label).foregroundStyle(P.ink)
                            }
                            .padding(.horizontal, 7).frame(height: 22)
                            .background(Capsule().fill(P.surface))
                            .overlay(Capsule().stroke(P.hairlineStrong, lineWidth: 0.5))
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel("Stop task")
                    }
                    .padding(.bottom, 8)
                    ZStack(alignment: .topLeading) {
                        Rectangle().fill(P.hairlineStrong).frame(width: 1).padding(.leading, 7.5).padding(.vertical, 8)
                        VStack(alignment: .leading, spacing: 0) {
                            ForEach(t.steps) { s in
                                stepRow(s, time: ctx.date.timeIntervalSinceReferenceDate)
                                    .transition(.move(edge: .top).combined(with: .opacity))
                            }
                        }
                    }
                }
                .padding(10)
                .background(RoundedRectangle(cornerRadius: Theme.Radius.card).fill(P.surfaceSunken))
                .animation(Theme.Motion.soft, value: t.steps)
            }
        }
    }

    func stepRow(_ s: Step, time: Double) -> some View {
        HStack(spacing: 8) {
            StepGlyph(status: s.status, time: time).background(Circle().fill(P.surfaceSunken))
            Text(s.text).font(s.status == .active || s.status == .waiting ? T.headline : T.body)
                .foregroundStyle(s.status == .todo ? P.ink3 : P.ink).lineLimit(1)
            Spacer()
            if s.status == .waiting {
                Text("in \(state.countdown) s").font(T.mono).foregroundStyle(P.hold)
            } else if s.totalMs > 0 {
                Text(String(format: "%.1f s", s.totalMs / 1000)).font(T.mono.monospacedDigit()).foregroundStyle(P.ink3)
            }
        }
        .frame(height: 24)
        .help(s.error ?? "")
        .accessibilityElement(children: .combine)
        .accessibilityValue("\(s.status.rawValue), \(String(format: "%.1f", s.totalMs / 1000)) seconds\(s.error.map { ", \($0)" } ?? "")")
    }

    var recent: some View {
        VStack(alignment: .leading, spacing: 6) {
            SectionHeader(text: L("Recent"), trailing: AnyView(Button("See all", action: openHistory).buttonStyle(LinkButton())))
            if state.recent.isEmpty {
                Text("Nothing yet. Ask for something above.").font(T.callout).foregroundStyle(P.ink2).frame(height: 26)
            }
            ForEach(state.recent) { t in
                HStack(spacing: 8) {
                    StepGlyph(status: t.historyStatus.glyph)
                    Text(t.question ?? t.title).font(T.body).foregroundStyle(P.ink).lineLimit(1).truncationMode(.middle)
                    Spacer()
                    if t.question == nil {
                        Text(formatDuration(t.duration)).font(T.mono.monospacedDigit()).foregroundStyle(P.ink3)
                    } else {
                        Text("Needs an answer").font(T.caption).foregroundStyle(P.ink2).fixedSize()
                    }
                    Text(ago(t.started)).font(T.caption).foregroundStyle(P.ink3).frame(width: 34, alignment: .trailing)
                }
                .frame(height: 26)
                .accessibilityElement(children: .combine)
                .accessibilityValue(t.historyStatus.label)
            }
        }
    }

    var footer: some View {
        HStack(spacing: 14) {
            Button("Overview", action: openOverview).buttonStyle(LinkButton())
            Button("History", action: openHistory).buttonStyle(LinkButton())
            Button("Settings", action: openSettings).buttonStyle(LinkButton())
            Spacer()
            Button("Quit") { NSApp.terminate(nil) }.buttonStyle(LinkButton())
        }
    }

    func elapsed(_ s: Double) -> String { String(format: "%d:%02d", Int(s) / 60, Int(s) % 60) }

    func ago(_ d: Date) -> String {
        let s = Date().timeIntervalSince(d)
        if s < 3600 { return "\(max(1, Int(s / 60))) m" }
        if s < 86400 { return "\(Int(s / 3600)) h" }
        let f = DateFormatter()
        f.dateFormat = "EEE"
        return f.string(from: d)
    }
}

/// The screen was locked while a task ran: it goes on only when the user says so.
struct PausedCard: View {
    @ObservedObject var state: AppState
    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Paused").font(T.headline).foregroundStyle(P.ink)
            Text("The screen was locked, so this task stopped before its next step. It looks at the screen again before it goes on.")
                .font(T.label).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
            HStack {
                Button("Continue") { state.continueTask() }.buttonStyle(PaperButton(strong: true))
                Button("Stop") { state.stop() }.buttonStyle(PaperButton(strong: false))
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .contain)
    }
}

/// The receipt in the command box, or the button that shows what undo does.
struct ReceiptSection: View {
    @ObservedObject var model: ReceiptModel
    var body: some View {
        if ReceiptStack.hasCard(model) {
            Divider().overlay(P.hairline)
            ReceiptStack(model: model).padding(14)
        }
        if model.offersDemo {
            Divider().overlay(P.hairline)
            Button("Try undo with sample files") { model.startDemo() }.buttonStyle(LinkButton())
                .frame(maxWidth: .infinity, alignment: .leading).padding(14)
                .help("Open PA moves a few sample files it made itself, then puts them back. Your files are not touched and no AI is used.")
        }
    }
}

/// A few phrases that work, and that anything else is fine too.
struct SayExamples: View {
    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            ForEach(OpenPA.sayExamples, id: \.say) { e in
                HStack(alignment: .firstTextBaseline, spacing: 6) {
                    Text("\u{201C}\(e.say)\u{201D}").font(T.callout).foregroundStyle(P.ink)
                    Spacer(minLength: 4)
                    Text(Words.screen(e.does)).font(T.caption).foregroundStyle(P.ink2)
                }
                .accessibilityElement(children: .combine)
            }
            Text("These need no AI. Anything else you ask goes to the AI you chose.")
                .font(T.caption).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
        }
        .padding(8)
        .background(RoundedRectangle(cornerRadius: Theme.Radius.field).fill(P.surfaceSunken))
    }
}

/// What push to talk heard, with one click to fix it.
struct HeardRow: View {
    @ObservedObject var state: AppState
    let heard: SpeechHeard
    var body: some View {
        HStack(alignment: .top, spacing: 8) {
            Image(systemName: heard.status == .run ? "waveform" : "questionmark.circle.fill")
                .font(.system(size: 11)).foregroundStyle(heard.status == .run ? P.ink3 : P.hold).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(heard.status == .run ? "Heard: \u{201C}\(heard.text)\u{201D}" : AppState.heardNote(heard))
                    .font(T.callout).foregroundStyle(P.ink2).lineLimit(3).fixedSize(horizontal: false, vertical: true)
                    .textSelection(.enabled)
            }
            Spacer(minLength: 0)
            if heard.heard != nil {
                Button(heard.text.hasPrefix("undo") ? L("Undo") : L("Yes")) { state.answerHeard() }.buttonStyle(LinkButton())
                    .accessibilityHint("Does what the question asks.")
            }
            if heard.status == .run || state.draft != (heard.heard ?? heard.text) {
                Button("Edit") { state.editHeard() }.buttonStyle(LinkButton())
                    .accessibilityHint("Puts what was heard in the box. Return stops the request it started and runs the fixed one.")
            }
        }
        .accessibilityElement(children: .contain)
    }
}
