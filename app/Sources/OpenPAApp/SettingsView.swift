import OpenPAClient
import OpenPACore
import SwiftUI

/// Settings: 700 x 520, sidebar + grouped forms.
/// Saved on Return or when the field is left, not at each letter: it restarts the brain.
private struct WordsField: View {
    let save: (String) -> Void
    let saved: String
    @State private var text: String
    @FocusState private var editing: Bool

    init(words: String, save: @escaping (String) -> Void) {
        saved = words
        self.save = save
        _text = State(initialValue: words)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            TextField("Names and words to expect", text: $text, prompt: Text("Priya, Kubernetes"))
                .focused($editing)
                .onSubmit(keep)
                .onChange(of: editing) { _, on in if !on { keep() } }
                .onDisappear(perform: keep)
            Text("For names speech gets wrong. Put a comma between them. macOS dictation, a Whisper server, OpenAI, Groq and Gemini use them, and a company gets them along with your voice. The other models on this Mac cannot.")
                .font(T.callout).foregroundStyle(P.ink2)
        }
    }

    private func keep() {
        let new = BrainLaunch.Voice.words(text).joined(separator: ", ")
        text = new
        if new != saved { save(new) }
    }
}

struct SettingsView: View {
    enum Pane: String, CaseIterable, Identifiable {
        case general = "General", voice = "Voice", models = "Models", safety = "Safety", routines = "Routines", logins = "Logins", shortcuts = "Shortcuts", privacy = "Privacy", about = "About"
        var id: String { rawValue }
        var icon: (String, Color) {
            switch self {
            case .general: return ("gearshape.fill", .gray)
            case .voice: return ("mic.fill", P.canopyFill)
            case .models: return ("cpu", P.sky)
            case .safety: return ("shield.fill", P.hold)
            case .routines: return ("repeat", P.sky)
            case .logins: return ("key.fill", P.landed)
            case .shortcuts: return ("command", .gray)
            case .privacy: return ("lock.fill", P.landed)
            case .about: return ("info", .gray)
            }
        }
    }

    @ObservedObject var state: AppState
    @StateObject var appNotes = AppNotesModel()
    @StateObject var speechModels = SpeechModels()  // here, so a download outlives a change of page
    @ViewState var reportNote: String?
    @ViewState var noteApp = ""
    @ViewState var noteText = ""
    /// The app whose notes Remove is about to delete (asks first).
    @ViewState var removeNotesApp: String?

    var body: some View { screen.environment(\.locale, Words.screens) }

    @ViewBuilder private var screen: some View {
        NavigationSplitView {
            List(Pane.allCases, selection: $state.settingsPane) { p in
                Label {
                    Text(Words.screen(p.rawValue)).font(T.body)
                } icon: {
                    Image(systemName: p.icon.0).font(.system(size: 10, weight: .semibold)).foregroundStyle(.white)
                        .frame(width: 20, height: 20)
                        .background(RoundedRectangle(cornerRadius: 5).fill(p.icon.1.opacity(0.85)))
                }
                .tag(p)
            }
            .navigationSplitViewColumnWidth(170)
        } detail: {
            Group {
                switch state.settingsPane ?? .general {
                case .general: general
                case .models: models
                case .safety: safety
                case .privacy: privacy
                case .routines: RoutinesPane(state: state)
                case .logins: LoginsPane(state: state)
                case .shortcuts: shortcuts
                case .voice: voice
                case .about: about
                }
            }
            .formStyle(.grouped)
            .toggleStyle(CanopySwitch())
            .safeAreaInset(edge: .top, spacing: 0) {
                Text(Words.screen((state.settingsPane ?? .general).rawValue)).font(T.title).foregroundStyle(P.ink)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.horizontal, 20).padding(.top, 14).padding(.bottom, 8).background(.bar)
            }
        }
        .tint(P.canopyFill)
        .frame(width: 700, height: 520)
    }

    var general: some View {
        Form {
            Section(header: FormHeader(L("Behaviour"))) {
                LabeledContent("Input mode") {
                    ModeSegments(mode: state.modePick, driveAllowed: state.driveConsent).frame(width: 320)
                }
                VStack(alignment: .leading, spacing: 2) {
                    HStack {
                        Text("Speed").accessibilityHidden(true)
                        Spacer()
                        Text("Careful").font(T.caption).foregroundStyle(P.ink3)
                        Slider(value: $state.speed, in: 0...1, step: 0.5).frame(width: 150)
                            .accessibilityLabel("Speed")
                        Text("Fast").font(T.caption).foregroundStyle(P.ink3)
                    }
                    Text("Careful waits for the screen to settle after every step.").font(T.callout).foregroundStyle(P.ink2)
                }
                VStack(alignment: .leading, spacing: 2) {
                    Picker("Language", selection: $state.language) {
                        ForEach(Words.languages, id: \.code) { Text(Words.screen($0.name)).tag($0.code) }
                    }
                    if !state.language.isEmpty {
                        Text(L("The privacy statements, setup and spoken commands are in English for now."))
                            .font(T.callout).foregroundStyle(P.ink2)
                        if ["hi", "ta"].contains(state.language) {
                            Text(Words.say("general.language.beta", "This translation is new and no native speaker has checked it yet."))
                                .font(T.callout).foregroundStyle(P.ink2)
                        }
                    }
                }
                Toggle("Show the pointer while Open PA works", isOn: $state.showBuddy)
                Toggle("Keep it beside my cursor when idle", isOn: $state.followCursor)
            }
            Section(header: FormHeader(L("Drawing on screen"))) {
                Toggle(isOn: $state.drawingOn) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Let Open PA draw on my screen")
                        Text("Boxes, arrows, numbered steps, notes and written answers. Esc clears them; click one to dismiss it.")
                            .font(T.callout).foregroundStyle(P.ink2)
                    }
                }
                Toggle(isOn: $state.drawingsVisible) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Let the model see its drawings")
                        Text("On: the drawings are in the screenshots, so the model can check where it drew. Private mode never includes them.")
                            .font(T.callout).foregroundStyle(P.ink2)
                    }
                }
                Picker("Pointer speed", selection: $state.cursorSpeed) {
                    Text("Slow").tag(Theme.Buddy.Speed.slow)
                    Text("Normal").tag(Theme.Buddy.Speed.normal)
                    Text("Fast").tag(Theme.Buddy.Speed.fast)
                }
                .pickerStyle(.segmented)
            }
            startupSection
            AwayNoticeSection(away: state.away)
            safetySection
            brainSection
            Section(header: FormHeader(L("Setup"))) {
                LabeledContent("Onboarding") {
                    Button("Run onboarding again") { state.runOnboarding() }
                        .accessibilityHint("Opens the first-run setup from the start. Your settings and consent stay.")
                }
            }
        }
    }

    var safetySection: some View {
        Section(header: FormHeader(L("Safety"))) {
            Toggle(isOn: $state.confirmRisky) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("Ask before sending, deleting, paying or entering a password")
                    Text("Off: Open PA asks only before quitting an app or closing a window or tab.").font(T.callout).foregroundStyle(P.ink2)
                }
            }
            Stepper(value: $state.countdown, in: 1...10) {
                VStack(alignment: .leading, spacing: 2) {
                    HStack { Text("Countdown"); Spacer(); Text("\(state.countdown) s").font(T.mono.monospacedDigit()).foregroundStyle(P.ink2) }
                    Text("How long a confirmation waits. If you don't choose Now, Open PA does not do it.").font(T.callout).foregroundStyle(P.ink2)
                }
            }
            Toggle(isOn: $state.driveConsent) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("Allow Drive mode")
                    Text("Drive uses your real mouse and keyboard. Press Esc twice to stop.").font(T.callout).foregroundStyle(P.ink2)
                }
            }
            LabeledContent("Stop") { Text("Esc twice, always on").foregroundStyle(P.ink2) }
            VStack(alignment: .leading, spacing: 4) {
                Picker("Pointer tolerance", selection: $state.pointerTolerance) {
                    ForEach(PointerTolerance.allCases, id: \.self) { Text(Words.screen($0.title)).tag($0) }
                }
                .pickerStyle(.segmented)
                Text(Words.screen(state.pointerTolerance.note) + " " + L("Used in Drive and Dry-run.")).font(T.callout).foregroundStyle(P.ink2)
            }
        }
    }

    var brainSection: some View {
        Section(header: FormHeader(L("Brain"))) {
            LabeledContent("Brain") {
                HStack(spacing: 8) {
                    statusDot
                    TextField("Brain address", text: $state.brainURL).labelsHidden().font(T.mono).textFieldStyle(.roundedBorder).frame(width: 230)
                    if state.offersRetry { Button("Retry") { state.connect() } }
                }
            }
            if let remote = state.remoteBrainNote, state.brainNote?.hasPrefix(remote) != true {
                Label(remote, systemImage: "network").font(T.callout).foregroundStyle(P.ink)
            }
            if let note = state.brainNote {
                Text(note).font(T.callout).foregroundStyle(P.ink2).textSelection(.enabled)
            }
            if let host = state.lanHostAwaitingAllow {
                VStack(alignment: .leading, spacing: 4) {
                    Text("Plain ws:// to \(host) is unencrypted: anyone on your network could see your screen frames.")
                        .font(T.callout).foregroundStyle(P.ink2)
                    Button("Allow plain ws:// to \(host)") {
                        state.allowedLANBrainHost = host
                        state.connect()
                    }
                }
            }
            Toggle(isOn: $state.autoStartBrain) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("Start the brain automatically")
                    Text("When nothing answers at a local brain URL, Open PA starts one with your AI list.")
                        .font(T.callout).foregroundStyle(P.ink2)
                }
            }
        }
    }

    var statusDot: some View {
        let (text, color): (String, Color) = {
            switch state.status {
            case .connected: return (L("Connected"), P.landed)
            case .connecting: return (L("Connecting"), P.hold)
            case .unreachable: return (L("Not reachable"), P.cutaway)
            case .off: return (L("Not connected"), P.ink3)
            }
        }()
        return HStack(spacing: 5) {
            Circle().fill(color).frame(width: 6, height: 6)
            Text(text).font(T.caption).foregroundStyle(P.ink2)
        }
    }

    var models: some View {
        ScrollView {
            ModelsView(state: state).padding(20)
            Form { brainSection }.scrollDisabled(true).fixedSize(horizontal: false, vertical: true)
        }
    }

    var safety: some View { Form { safetySection } }

    var privacy: some View {
        Form {
            Section(header: FormHeader(L("What leaves your Mac"))) {
                Picker("Share", selection: $state.captureMode) {
                    Text("Whole screen").tag(CaptureMode.screen)
                    Text("Private mode: one app").tag(CaptureMode.app)
                }
                if state.captureMode == .app {
                    Picker("App to share", selection: $state.privateApp) {
                        Text("Pick an app").tag("")
                        ForEach(Self.appChoices(state.privateApp), id: \.self) { Text($0).tag($0) }
                    }
                }
                Text(state.sendingText + ".").font(T.callout).foregroundStyle(P.ink2)
                Text(state.captureMode == .screen
                     ? L("Every window on the display you are using streams to the model while Open PA runs, plus your voice and the text of the app you are using: names of buttons and what is in the fields you can see.")
                     : L("Only that app's windows are sent; everything else is blacked out, and Open PA reads and acts in that app only."))
                    .font(T.callout).foregroundStyle(P.ink2)
                if state.companion.memoryEnabled {
                    Text(state.shownRecipients.isEmpty ? Disclosure.memoryLocal : Disclosure.memorySent)
                        .font(T.callout).foregroundStyle(P.ink2)
                }
                if appNotes.answer.enabled, !appNotes.answer.apps.isEmpty {
                    Text(Disclosure.appNotesLine(recipient: state.notesRecipient))
                        .font(T.callout).foregroundStyle(P.ink2)
                }
            }
            Section(header: FormHeader(L("What the model sees"))) {
                Toggle("Let the model see Open PA", isOn: $state.letModelSeeOpenPA)
                Text("Off: the buddy, pills and popover are hidden from screen capture.").font(T.callout).foregroundStyle(P.ink2)
            }
            NeverTouchSection(state: state)
            memorySection
            appNotesSection
            PermissionsSection(state: state)
        }
    }

    /// Running apps for the Private mode picker, keeping the saved one listed.
    static func appChoices(_ saved: String) -> [String] {
        var apps = AppState.shareableApps()
        if !saved.isEmpty, !apps.contains(saved) { apps.insert(saved, at: 0) }
        return apps
    }

    var shortcuts: some View {
        Form {
            Section(header: FormHeader(L("Keys"))) {
                LabeledContent("Push to talk (hold)") {
                    ShortcutRecorder(name: L("Push to talk (hold)"), current: state.companion.talk, others: [state.companion.stop, state.companion.open, state.companion.undo, state.companion.dictate],
                                     clearable: false) { s in
                        if let s { state.companion.talk = s }
                    }
                }
                LabeledContent("Type what I say (hold)") {
                    ShortcutRecorder(name: L("Type what I say (hold)"), current: state.companion.dictate,
                                     others: [state.companion.talk, state.companion.stop, state.companion.open, state.companion.undo],
                                     clearable: true) { s in
                        state.companion.dictate = s
                    }
                }
                if let note = state.dictateShortcutNote { Text(note).font(T.callout).foregroundStyle(P.cutaway) }
                Text("Your words go into the field you are in, instead of being run as a task. Needs On this Mac in Settings > Voice. Never into a password field, and undo takes them out again.")
                    .font(T.callout).foregroundStyle(P.ink2)
                LabeledContent("Open the command box") {
                    ShortcutRecorder(name: L("Open the command box"), current: state.companion.open, others: [state.companion.talk, state.companion.stop, state.companion.undo, state.companion.dictate],
                                     clearable: true) { s in
                        state.companion.open = s
                    }
                }
                if let note = state.openShortcutNote { Text(note).font(T.callout).foregroundStyle(P.cutaway) }
                LabeledContent("Undo the last task") {
                    ShortcutRecorder(name: L("Undo the last task"), current: state.companion.undo,
                                     others: [state.companion.talk, state.companion.stop, state.companion.open, state.companion.dictate], clearable: true) { s in
                        state.companion.undo = s
                    }
                }
                if let note = state.undoShortcutNote { Text(note).font(T.callout).foregroundStyle(P.cutaway) }
                Text("Works from any app. It shows what would be undone; Return undoes it, Esc keeps it. You can also say \u{201C}\(ReceiptModel.clearPhrase)\u{201D}.")
                    .font(T.callout).foregroundStyle(P.ink2)
                LabeledContent("Stop everything") { Keycap(text: "Esc Esc") }
                LabeledContent("Also stop with") {
                    ShortcutRecorder(name: L("Also stop with"), current: state.companion.stop, others: [state.companion.talk, state.companion.open, state.companion.undo, state.companion.dictate],
                                     clearable: true) { s in
                        state.companion.stop = s
                    }
                }
                LabeledContent("Confirm / cancel") { HStack { Keycap(text: "Return"); Keycap(text: "Esc") } }
                if let note = state.shortcutNote { Text(note).font(T.callout).foregroundStyle(P.cutaway) }
                Text("Esc twice always stops everything and cannot be changed. Shortcuts macOS already uses (Spotlight, screenshots, app switching and others) are refused.")
                    .font(T.callout).foregroundStyle(P.ink2)
                if state.companion.talk != .defaultTalk {
                    Button("Restore ⌃Space") { state.companion.talk = .defaultTalk }.buttonStyle(LinkButton())
                }
            }
        }
    }

    @ViewState var microphoneList: [AudioInputDevice] = []

    var voice: some View {
        Form {
            Section(header: FormHeader(L("Voice"))) {
                Picker("Microphone", selection: Binding(get: { state.companion.microphoneUID ?? "" },
                                                        set: { state.companion.microphoneUID = $0.isEmpty ? nil : $0 })) {
                    Text("System default").tag("")
                    ForEach(microphoneList) { Text($0.name).tag($0.uid) }
                    if let uid = state.companion.microphoneUID, MicrophoneChoice.resolve(uid: uid, in: microphoneList) == nil {
                        Text("Not connected (system default)").tag(uid)
                    }
                }
                LabeledContent("Format") { Text("24 kHz mono, 40 ms chunks").font(T.mono).foregroundStyle(P.ink2) }
                Text("The microphone opens while you hold the talk keys, and stays open while Live is on. A chosen microphone that is unplugged falls back to the system default.")
                    .font(T.callout).foregroundStyle(P.ink2)
            }
            Section(header: FormHeader(L("Speech to text"))) {
                Toggle(isOn: Binding(get: { state.voiceLocal }, set: { on in state.setVoiceLocal(on) })) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Voice stays on this Mac")
                        Text("Your speech is turned into text by a Whisper server on this Mac (\(BrainLaunch.Voice.localURL)), never sent to a cloud service. The text of your request still goes to the AI in use. Live mode stays off while this is on, because it streams your voice to its model. You start that server yourself.")
                            .font(T.callout).foregroundStyle(P.ink2)
                        if SpeechChoice.staysHere(state.speechModel) {
                            // Off here does not mean Live can start, nor that the voice leaves.
                            Text("Speech recognition below already keeps your voice on this Mac, also with this switch off.")
                                .font(T.callout).foregroundStyle(P.ink2)
                        }
                    }
                }
                Picker("Language", selection: Binding(get: { state.voiceLanguage }, set: { code in
                    state.voiceLanguage = code
                    state.brainSettingsChanged()
                })) {
                    ForEach(BrainLaunch.Voice.languages, id: \.code) { Text(Words.screen($0.name)).tag($0.code) }
                }
                Text("The language you speak. It goes to speech to text and tells the model how to read your request. Applies to the brain Open PA starts.")
                    .font(T.callout).foregroundStyle(P.ink2)
                WordsField(words: state.speechWords) { words in
                    state.speechWords = words
                    state.brainSettingsChanged()
                }
            }
            SpeechRecognitionSection(state: state, models: speechModels)
            WakeSection(state: state)
            spokenReplies
        }
        .onAppear { microphoneList = state.microphones.inputDevices() }
    }

    @ViewBuilder var spokenReplies: some View {
        Section(header: FormHeader(L("Spoken replies"))) {
            Toggle(isOn: $state.voiceOn) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("Speak replies")
                    Text("Off by default. Answers are always written on screen; this reads them out loud too.")
                        .font(T.callout).foregroundStyle(P.ink2)
                }
            }
            Picker("Voice", selection: $state.voiceName) {
                Text("Matches the reply's language").tag("")
                ForEach(SystemSpeech.voices, id: \.id) { v in Text(v.name).tag(v.id) }
            }
            .disabled(!state.voiceOn)
            HStack {
                Text("Rate").accessibilityHidden(true)
                Spacer()
                Text("Slow").font(T.caption).foregroundStyle(P.ink3)
                Slider(value: $state.voiceRate, in: 0...1).frame(width: 150)
                    .accessibilityLabel("Speech rate")
                Text("Fast").font(T.caption).foregroundStyle(P.ink3)
            }
            .disabled(!state.voiceOn)
            LabeledContent("Test") {
                Button("Play a test reply") { state.playTestReply() }
                    .accessibilityHint("Speaks one sample line in the chosen voice. No microphone needed.")
            }
            .disabled(!state.voiceOn)
            Text("Spoken by this Mac's own voices: no key, nothing leaves your computer. Short on purpose; the whole answer stays on screen. Passwords, keys and long codes are never read out. The talk keys or Esc stop it at once.")
                .font(T.callout).foregroundStyle(P.ink2)
        }
    }

    @ViewState var launchAtLogin = false
    @ViewState var launchNote: String?

    var startupSection: some View {
        Section(header: FormHeader(L("Startup"))) {
            Toggle("Open Open PA at login", isOn: Binding(get: { launchAtLogin }, set: { on in
                state.loginItem.set(on)
                launchAtLogin = state.loginItem.isOn
                launchNote = state.loginItem.note
            }))
            if let launchNote { Text(launchNote).font(T.callout).foregroundStyle(P.ink2) }
            Toggle(isOn: $state.tellNewVersion) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("Tell me when there is a new version")
                    Text("Asks GitHub at most once a day for the public list of versions. It says nothing about you. You only get a link: nothing downloads or installs itself.")
                        .font(T.callout).foregroundStyle(P.ink2)
                }
            }
            if UpdateCheck.enabled() {
                Toggle(isOn: $state.updateDaily) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Check for updates once a day")
                        Text("Asks GitHub for a newer signed release and only tells you; nothing downloads without your OK. Off: Open PA checks only when you pick Check for Updates in the menu-bar icon's right-click menu.")
                            .font(T.callout).foregroundStyle(P.ink2)
                    }
                }
            }
        }
        .onAppear {
            launchAtLogin = state.loginItem.isOn
            launchNote = state.loginItem.note
        }
    }

    @ViewState var memoryContents = MemoryStore.Contents()

    var memorySection: some View {
        Section(header: FormHeader(L("Memory"))) {
            Toggle(isOn: $state.companion.memoryEnabled) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("Remember my recent tasks and preferences")
                    Text("Kept only on this Mac in ~/.openpa/memory.json (readable by you alone). A short summary goes to the AI in use with each request, so it plans with your context. Nothing else leaves the Mac.")
                        .font(T.callout).foregroundStyle(P.ink2)
                    let omitted = state.companion.memoryEnabled ? MemoryStore.omittedFromContext(memoryContents) : 0
                    if omitted > 0 {
                        Text(omitted == 1 ? L("1 saved entry does not fit in the summary. It stays saved here.")
                             : L("\(omitted) saved entries do not fit in the summary. They stay saved here."))
                            .font(T.callout).foregroundStyle(P.ink2)
                    }
                }
            }
            if memoryContents.isEmpty {
                Text("Nothing remembered yet.").font(T.callout).foregroundStyle(P.ink3)
            } else {
                ForEach(memoryContents.preferences) { e in
                    LabeledContent("Preference") { Text(e.text).font(T.callout).lineLimit(2).textSelection(.enabled) }
                }
                ForEach(memoryContents.tasks) { e in
                    LabeledContent("Task") { Text(e.text).font(T.callout).lineLimit(1).truncationMode(.middle).textSelection(.enabled) }
                }
            }
            Button("Clear memory") {
                state.clearMemory()
                memoryContents = state.memory.load()
            }
            .disabled(memoryContents.isEmpty && !state.memory.hasFile)
        }
        .onReceive(state.objectWillChange) { _ in memoryContents = state.memory.contents }
        .onAppear { memoryContents = state.memory.load() }
    }

    /// Per-app notes (#143): the brain keeps them and sends an app's notes
    /// only while that app is the one Open PA works in or the one in front.
    var appNotesSection: some View {
        Section(header: FormHeader(L("Notes"))) {
            Text("What the model should keep in mind, in every app or in one, such as how to sign emails in your mail app. Notes for every app go along with each request. An app's notes are sent only with requests while that app is the one Open PA works in or the one in front, never for other apps. They never turn confirmations off.")
                .font(T.callout).foregroundStyle(P.ink2)
            Text(Disclosure.appNotesLine(recipient: state.notesRecipient)).font(T.callout).foregroundStyle(P.ink2)
            if !appNotes.answer.enabled {
                Text("Notes are off in the brain's config (app_notes = false), so none are sent.")
                    .font(T.callout).foregroundStyle(P.ink3)
            }
            ForEach(appNotes.answer.appNames, id: \.self) { app in
                LabeledContent(AppNotesModel.title(app)) {
                    HStack(alignment: .top) {
                        VStack(alignment: .leading, spacing: 2) {
                            // Keyed by position, never by the text: two equal notes
                            // would make SwiftUI log a fault that quotes them.
                            ForEach(Array((appNotes.answer.apps[app] ?? []).enumerated()), id: \.offset) { _, line in
                                Text(line).font(T.callout).lineLimit(2).textSelection(.enabled)
                            }
                        }
                        Button("Remove") { removeNotesApp = app }
                            .disabled(appNotes.working)
                    }
                }
            }
            Picker("App", selection: $noteApp) {
                Text("Choose a running app").tag("")
                Text(AppNotesModel.title(AppNotesModel.everyApp)).tag(AppNotesModel.everyApp)
                ForEach(AppNotesModel.noteChoices(running: appNotes.choices,
                                                  saved: appNotes.answer.appNames,
                                                  selected: noteApp), id: \.self) { Text($0).tag($0) }
            }
            TextField("Note", text: $noteText, prompt: Text("One line, up to 200 characters"))
            Button("Add note") {
                let app = noteApp, note = noteText
                appNotes.add(app: app, note: note) { ok in
                    if ok, noteApp == app, noteText == note { noteText = "" }
                }
            }
            .disabled(appNotes.working || noteApp.isEmpty || noteText.trimmingCharacters(in: .whitespaces).isEmpty)
            if let why = appNotes.error { Text(why).font(T.callout).foregroundStyle(P.cutaway) }
        }
        .confirmationDialog(
            "Remove all notes for \(AppNotesModel.title(removeNotesApp ?? "this app"))?",
            isPresented: Binding(get: { removeNotesApp != nil }, set: { if !$0 { removeNotesApp = nil } }),
            titleVisibility: .visible
        ) {
            Button("Remove all notes", role: .destructive) {
                if let app = removeNotesApp { appNotes.remove(app: app) }
                removeNotesApp = nil
            }
            Button("Cancel", role: .cancel) { removeNotesApp = nil }
        } message: {
            Text("Every one of these notes is deleted. This cannot be undone.")
        }
        .onAppear {
            appNotes.refreshChoices()
            appNotes.refresh()
        }
    }

    var about: some View {
        Form {
            Section {
                HStack(spacing: 12) {
                    MarkView(size: 36)
                    VStack(alignment: .leading) {
                        Text("Open PA").font(T.title)
                        Text("Version \(OpenPA.version). Open source, model-agnostic.").font(T.callout).foregroundStyle(P.ink2)
                    }
                }
            }
            Section(header: FormHeader(L("Something not working?"))) {
                HStack {
                    Button("Copy a report") { reportNote = state.pasteboard.write(state.diagnosticReport()) ? L("Copied") : L("Could not copy") }
                    if let reportNote { Text(reportNote).font(T.caption).foregroundStyle(P.ink2) }
                }
                Text(DiagnosticReport.contents).font(T.callout).foregroundStyle(P.ink2)
            }
        }
    }
}

/// Settings > Privacy: what macOS allows now, read again on each return to the app.
struct PermissionsSection: View {
    @ObservedObject var state: AppState
    @StateObject var mic = MicrophonePermission()
    @ViewState private var returns = 0

    var body: some View {
        Section(header: FormHeader(L("Permissions"))) {
            let _ = returns  // read them again after each return to the app
            let granted = state.currentPermissions()
            permissionRow(L("Screen Recording"), granted.screenRecordingWorks) {
                PermissionsModel.open("Privacy_ScreenCapture")
            }
            permissionRow(ControlPermission.name(), granted.accessibility) {
                PermissionsModel.open("Privacy_Accessibility")
            }
            if let note = ControlPermission.note() {
                Text(note).font(T.callout).foregroundStyle(P.ink2)
            }
            if let stale = InputReadiness.staleGrantNote(granted) {
                Text(stale).font(T.callout).foregroundStyle(P.ink2)
            }
            permissionRow(L("Microphone"), mic.status == .authorized,
                          button: mic.status == .notDetermined ? L("Allow") : L("Open")) {
                Task { await mic.resolve { PermissionsModel.open("Privacy_Microphone") } }
            }
            .disabled(mic.requesting)
            .onAppear { mic.refresh() }
            .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
                mic.refresh()
                returns += 1
            }
        }
    }

    func permissionRow(_ name: String, _ ok: Bool, button: String = L("Open"), action: @escaping () -> Void) -> some View {
        LabeledContent(name) {
            HStack {
                Image(systemName: ok ? "checkmark.circle.fill" : "circle").foregroundStyle(ok ? P.landed : P.ink3)
                Button(button, action: action)
            }
        }
    }
}
