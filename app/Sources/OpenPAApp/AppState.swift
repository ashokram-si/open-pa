import AppKit
import AVFoundation
import Combine
import OpenPAClient
import OpenPACore
import Security

/// One executed line and its six clocks (ms), for the popover and History.
struct Step: Identifiable, Codable, Equatable {
    enum Status: String, Codable { case done, active, waiting, todo, failed }
    var id: String  // cmd_id
    var line: String
    var text: String  // plain words: "Typed \"Jev\""
    var status: Status
    var ok = true
    var via = ""
    var error: String?  // why it did not run or did not work
    var see: Double?, send: Double?, think: Double?, act: Double?, app: Double?, check: Double?
    var waitedMs: Double?  // confirmation wait inside Act
    var totalMs: Double { [see, send, think, act, app, check].compactMap { $0 }.reduce(0, +) }
}

struct TaskRecord: Identifiable, Codable, Equatable {
    /// A UUID the app assigns when it first sees the task. Older history.json
    /// records kept the brain's task id here; they still load.
    var id: String
    /// "<brain session>/<task id>": the brain numbers tasks from 1 in every
    /// session, so the raw task id is not unique. Nil in older records.
    var run: String?
    var title: String
    var state: String  // active | queued | done | stopped
    var started: Date
    var ended: Date?
    var mode: String
    var notes: [String] = []
    var steps: [Step] = []
    /// It ended on a question for the user. Nil in older records.
    var needsAnswer: Bool?
    var question: String? { state == "done" && needsAnswer == true ? notes.last : nil }
    var duration: Double { (ended ?? Date()).timeIntervalSince(started) }
    var landed: Bool { state == "done" }

    var historyStatus: (glyph: Step.Status, label: String) {
        switch state {
        case "active": return (.active, L("In progress"))
        case "queued": return (.todo, L("Queued"))
        case "done": return needsAnswer == true ? (.waiting, L("Needs an answer")) : (.done, L("Completed"))
        case "stopped": return (.failed, L("Stopped"))
        case "interrupted": return (.failed, L("Interrupted"))
        default: return (.todo, L("Unknown status"))
        }
    }
}

/// A request waiting for the brain. A string literal is a typed request.
struct PendingText: Equatable, ExpressibleByStringLiteral {
    var text: String
    var replay = false
    /// The user fixed what push to talk heard.
    var corrects = false
    /// The Run button of a saved routine.
    var routine = false
    /// A timed routine that waits for the connection: when it was due.
    var due: Date?
    init(text: String, replay: Bool = false, corrects: Bool = false, routine: Bool = false, due: Date? = nil) {
        self.due = due
        self.routine = routine
        self.text = text
        self.replay = replay
        self.corrects = corrects
    }
    init(stringLiteral value: String) { self.init(text: value) }
}

/// History bookkeeping: brain events land on the record of their own run.
enum TaskBook {
    static func run(session: String?, task: String) -> String { "\(session ?? "")/\(task)" }

    /// Applies a task update; a task first seen gets a new record (fresh
    /// UUID, start time and mode) even when an older run had the same task id.
    static func update(_ t: TaskUpdated, session: String?, mode: String, in tasks: inout [TaskRecord], now: Date = Date()) {
        let key = run(session: session, task: t.task_id)
        if let i = tasks.firstIndex(where: { $0.run == key }) {
            tasks[i].state = t.state
            tasks[i].title = t.title
            if let n = t.notes { tasks[i].notes = n }
            tasks[i].needsAnswer = t.needsAnswer ? true : nil
            if t.state == "done" || t.state == "stopped" { tasks[i].ended = tasks[i].ended ?? now }
        } else {
            let ended: Date? = t.state == "done" || t.state == "stopped" ? now : nil
            tasks.insert(TaskRecord(id: UUID().uuidString, run: key, title: t.title, state: t.state, started: now, ended: ended,
                                    mode: mode, notes: t.notes ?? [], needsAnswer: t.needsAnswer ? true : nil), at: 0)
        }
        tasks = retainingHistory(tasks, session: session)
    }

    /// Keep the newest 200 finished records and this session's unfinished
    /// runs. An unfinished record of an earlier session (the app or the brain
    /// quit mid-task) never finishes, so it counts toward the 200 like a
    /// finished one instead of staying forever.
    static func retainingHistory(_ tasks: [TaskRecord], session: String?) -> [TaskRecord] {
        let prefix = run(session: session, task: "")
        var kept = 0
        return tasks.filter { task in
            if task.state == "active" || task.state == "queued", task.run?.hasPrefix(prefix) ?? false { return true }
            kept += 1
            return kept <= 200
        }
    }

    /// The active task of this session (never a stale record from history).
    static func activeIndex(session: String?, in tasks: [TaskRecord]) -> Int? {
        let prefix = run(session: session, task: "")
        return tasks.firstIndex { $0.state == "active" && ($0.run?.hasPrefix(prefix) ?? false) }
    }

    /// Records a finished command as a step of the active task, matching
    /// command ids within that record only.
    static func record(_ step: Step, session: String?, in tasks: inout [TaskRecord]) {
        guard let i = activeIndex(session: session, in: tasks) else { return }
        if let j = tasks[i].steps.firstIndex(where: { $0.id == step.id }) { tasks[i].steps[j] = step } else { tasks[i].steps.append(step) }
    }

    /// The step a clock report belongs to: command ids restart with each
    /// brain session, so only this session's records are searched.
    static func stepIndex(cmd: String, session: String?, in tasks: [TaskRecord]) -> (Int, Int)? {
        let prefix = run(session: session, task: "")
        for i in tasks.indices where tasks[i].run?.hasPrefix(prefix) ?? false {
            if let j = tasks[i].steps.firstIndex(where: { $0.id == cmd }) { return (i, j) }
        }
        return nil
    }
}

enum ConnectionStatus: Equatable { case off, connecting, connected, unreachable(String) }

/// The brain uses Listening between tasks even when the client microphone is closed.
struct MenuBarActivity {
    let label: BuddyState
    let microphoneOpen: Bool

    var displayLabel: BuddyState {
        guard label == .idle || label == .listening else { return label }
        return microphoneOpen ? .listening : .idle
    }

    var isActive: Bool {
        microphoneOpen || label == .thinking || label == .working || label == .waiting
    }
}

/// App-wide state. Settings persist in UserDefaults, history in Application
/// Support, API keys in the Keychain (never in files).
final class AppState: ObservableObject {
    /// Where settings persist. `--self-test` swaps in a throwaway suite before
    /// `shared` is first touched, so a test never changes the user's settings.
    /// Only the app's entry points set it. Tests pass their own store to
    /// `init(store:)` instead: tests run in parallel, and one that swapped this
    /// global changed the settings another test's AppState read.
    static var store = UserDefaults.standard
    /// Where task memory lives; `--self-test` points it at its own folder.
    static var memoryDirectory = MemoryStore.defaultDirectory
    static let shared = AppState(memory: MemoryStore(directory: memoryDirectory))

    @Published var mode: InputMode {
        didSet {
            defaults.set(mode.rawValue, forKey: "mode")
            if mode != oldValue, let active = session {
                active.close()
                session = nil
                status = .off
                cancelFirstLook("Stopped: the mode changed.")
                // The mode is fixed per session, so open a new one now. Waiting
                // for the next request left the app "Not connected", and
                // Live, which sends none, streaming its open mic to nothing.
                connect()
            }
        }
    }
    @Published var brainURL: String { didSet { defaults.set(brainURL, forKey: "brainURL") } }
    /// The one local-network host the user allowed plain ws:// to, in
    /// Settings > Models. A different host in the URL needs its own allow.
    @Published var allowedLANBrainHost: String? {
        didSet { defaults.set(allowedLANBrainHost, forKey: "allowedLANBrainHost") }
    }
    /// The user's AI list as the brain last told it, and the connection that
    /// changes it (AISettings.swift). Its consent is in the brain's own file.
    let ai: AISettings
    /// The macOS notification while the user is away (AwayNotice.swift).
    let away: AwayNotice
    let reminders = Reminders()
    /// The user's saved routines (AppState+Routines.swift).
    @Published var routines: [SavedRoutine] = [] { didSet { if oldValue != routines { routinesChanged() } } }
    /// The steps of the last finished task, which the user may save.
    @Published var routineOffer: RoutinePlan?
    /// The routine that runs because its time came: it stops at the first question.
    var timedRoutine: String?
    var routineClock: Timer?
    var now: () -> Date = Date.init
    var isAway: () -> Bool = { LockWatch.isAway() }
    @Published var driveConsent: Bool {
        didSet {
            defaults.set(driveConsent, forKey: "driveConsent")
            // The user decided about Drive here: the one-time Drive step has nothing left to ask.
            driveStepShown = true
            if !driveConsent && mode == .drive { mode = .background }
            // No pick: Drive is the default once it is allowed (DriveDefault.startMode), now as at the next start.
            if driveConsent && !modeChosen && mode == .background { mode = .drive }
        }
    }
    /// The user picked a mode (Settings, the popover, History, the Drive
    /// step). Without a pick the app runs Drive once it is allowed
    /// (DriveDefault.startMode). A mode set by code (Drive consent turned
    /// off) is not a pick.
    @Published var modeChosen: Bool { didSet { defaults.set(modeChosen, forKey: DriveDefault.chosenKey) } }
    /// The one-time Drive step was shown, answered or closed (DriveDefault.offersStep).
    @Published var driveStepShown: Bool { didSet { defaults.set(driveStepShown, forKey: DriveDefault.stepShownKey) } }
    /// Asks macOS for Input Monitoring, which Drive needs to stop at a touch
    /// of the mouse or keyboard. A seam: tests never raise the system prompt.
    var requestInputMonitoring: () -> Void = {
        if !UserInputTap.ensureListenAccess() { PermissionsModel.open("Privacy_ListenEvent") }
    }
    /// Ask before sending, deleting, paying or entering credentials (default
    /// on). Off: Open PA asks only before quitting an app or closing a window
    /// or tab. Sent to the brain in session.create.
    @Published var confirmRisky: Bool { didSet { defaults.set(confirmRisky, forKey: "confirmRisky"); captureChanged(oldValue != confirmRisky); updateWake() } }
    @Published var countdown: Int {
        didSet {
            let clamped = min(10, max(1, countdown))
            if clamped != countdown {
                countdown = clamped
                return
            }
            defaults.set(countdown, forKey: "countdown")
            session?.confirmCountdown = Double(countdown)
        }
    }
    @Published var showBuddy: Bool { didSet { defaults.set(showBuddy, forKey: "showBuddy"); overlay.model.visible = showBuddy } }
    @Published var followCursor: Bool { didSet { defaults.set(followCursor, forKey: "followCursor"); overlay.model.followPointer = followCursor } }
    @Published var speed: Double { didSet { defaults.set(speed, forKey: "speed") } }
    @Published var letModelSeeOpenPA: Bool { didSet { defaults.set(letModelSeeOpenPA, forKey: "seeOpenPA") } }
    /// Settings > Privacy: the apps the user added to the ones Open PA never
    /// touches. It counts at once, also for a task that runs.
    @Published var neverTouch: [PasswordManagers.App] {
        didSet {
            PasswordManagers.others = neverTouch
            // A list that can't be read stays as it is until the user starts a new one.
            if !neverTouchUnreadable { PasswordManagers.save(neverTouch, defaults) }
            captureChanged(oldValue != neverTouch)
        }
    }
    /// The saved list can't be read: nothing is done in any app, and the
    /// picture is black, until the user starts a new list.
    @Published private(set) var neverTouchUnreadable: Bool
    func startNewNeverTouchList() {
        PasswordManagers.reset(defaults)
        PasswordManagers.list = .init()
        neverTouchUnreadable = false
        neverTouch = []
        captureChanged(true)
    }
    /// Drawings (Settings > General): the model may draw on screen, sees its
    /// own drawings in the frames (on by default, so it can check them), and
    /// the companion glides at this speed.
    @Published var drawingOn: Bool {
        didSet { defaults.set(drawingOn, forKey: "drawingOn"); overlay.drawing.store.setPaused(!drawingOn) }
    }
    @Published var drawingsVisible: Bool {
        didSet {
            defaults.set(drawingsVisible, forKey: "drawingsVisible")
            overlay.drawing.setVisibleToModel(drawingsVisible)
            captureChanged(oldValue != drawingsVisible)
        }
    }
    /// The language of the question box, the receipt and undo. "" is English.
    @Published var language: String {
        didSet {
            defaults.set(language, forKey: "language")
            speak()
        }
    }
    func speak() {
        Words.use(Words.load(language, from: Words.folders(resources: Bundle.main.resourceURL, bundlePath: Bundle.main.bundlePath)))
        receipts.objectWillChange.send()
    }
    @Published var cursorSpeed: Theme.Buddy.Speed {
        didSet { defaults.set(cursorSpeed.rawValue, forKey: "cursorSpeed"); Theme.Buddy.speed = cursorSpeed }
    }
    @Published var onboarded: Bool { didSet { defaults.set(onboarded, forKey: "onboarded") } }
    /// `screen` (default): the whole display goes to the model. `app`: Private
    /// mode, only `privateApp`'s windows.
    @Published var captureMode: CaptureMode { didSet { defaults.set(captureMode.rawValue, forKey: "captureMode"); captureChanged(oldValue != captureMode) } }
    @Published var privateApp: String { didSet { defaults.set(privateApp, forKey: "privateApp"); captureChanged(oldValue != privateApp && captureMode == .app) } }
    /// The companies the user accepted in the disclosure (what Open PA
    /// sends, and to whom). Stored as a set, so turning Live on or switching
    /// the model to a company not in it asks again before any frame or audio
    /// goes there.
    @Published var consent: Disclosure.Consent {
        didSet { defaults.set(consent.stored, forKey: "disclosureRecipients") }
    }
    /// Live was asked for, but its company is not accepted yet: the
    /// disclosure names it, and accepting turns Live on.
    @Published var wantsLive = false
    /// Who receives data right now (with the Live model while Live is on or asked for).
    var shownRecipients: [String] { recipients(includeLive: live || wantsLive) }
    /// The first "I understand", and a yes for everyone who would receive data
    /// now. The AIs and voice services of the list have their own yes
    /// (`AIRoute.accepted`): the brain sends nothing to one without it, so
    /// they never wait here.
    /// No frame is sent before this (connect() waits for it).
    var disclosureAccepted: Bool { consent.covers(needsYes) }
    /// Recipients whose yes is this disclosure's: everyone the list has no yes for.
    var needsYes: [String] {
        let known = listReceivers
        return shownRecipients.filter { !known.contains($0) }
    }
    /// Set when something wanted to connect before the disclosure was accepted.
    @Published var needsDisclosure = false {
        didSet { disclosureAskedFor = needsDisclosure ? consent.unaccepted(needsYes) : [] }
    }
    /// The companies that request named, so another pick in Settings can tell
    /// a new question from the one already asked.
    private var disclosureAskedFor: [String] = []
    /// Settings > Models shows Retry: the brain did not answer, or nothing
    /// runs because the disclosure was closed without an answer (Retry asks again).
    var offersRetry: Bool {
        if case .unreachable = status { return true }
        return status == .off && needsDisclosure
    }
    /// Asks about a brain this app did not start, with a click; true is a yes.
    /// Set by the app delegate: without it the answer is no.
    var askAboutBrain: (_ place: String) -> Bool = { _ in false }
    /// Which program listens at a local address (`BrainPort.program`).
    var whichBrain: (URL) -> String? = BrainPort.program
    /// The program the user said yes to since the app started. Never saved.
    private var allowedBrain: String?

    /// A brain this app did not start could be any program, whatever it says
    /// about itself: the user says yes to it before anything reaches it, at
    /// each app start and when the program changes. A program macOS can't
    /// name to us is asked about every time. A self-test sends nothing real.
    func mayUseOtherBrain(at url: URL) -> Bool {
        if quietSessions { return true }
        let local = BrainLaunch.localEndpoint(url.absoluteString) != nil
        let program = local ? whichBrain(url) : url.absoluteString
        if let program, program == allowedBrain { return true }
        guard askAboutBrain(BrainLaunch.displayURL(url)) else { return false }
        allowedBrain = program
        return true
    }

    /// Shows the disclosure window (set by the app delegate).
    var showDisclosure: () -> Void = {}

    /// The user picks a mode (Settings, the popover, History, the Drive step).
    func chooseMode(_ m: InputMode) {
        modeChosen = true
        mode = m
    }

    /// Show the one-time Drive step before tasks start (DriveDefault.offersStep).
    var offersDriveStep: Bool {
        DriveDefault.offersStep(chosen: modeChosen, driveConsent: driveConsent, shown: driveStepShown)
    }

    /// The Drive step's buttons. Only "Use Drive" allows Drive: it is the
    /// user's own yes, never assumed. Either answer is a pick.
    func answerDriveStep(useDrive: Bool) {
        driveStepShown = true
        if useDrive {
            driveConsent = true
            chooseMode(.drive)
            requestInputMonitoring()
        } else {
            chooseMode(.background)
        }
    }

    /// The Drive step's window closed, by a button or its close button.
    /// Unanswered: Background, no consent, and the step is not shown again.
    /// True when it was closed unanswered. The caller then connects when
    /// `connectsAfterDriveStep`.
    @discardableResult
    func driveStepClosed() -> Bool {
        let unanswered = offersDriveStep
        if unanswered { driveStepShown = true }
        return unanswered
    }

    /// After the Drive step closes: connect, unless a session is already open
    /// or opening. An answer's mode change reconnects a session that was open
    /// (the onboarding dry run); a second connect would drop it.
    var connectsAfterDriveStep: Bool { session == nil && status != .connecting }

    @Published var autoStartBrain: Bool { didSet { defaults.set(autoStartBrain, forKey: "autoStartBrain") } }
    /// Settings > Startup: check GitHub for a signed newer release once a day.
    /// Off by default: until it is on, or the user clicks "Check for Updates...",
    /// Open PA makes no update request. It only tells; it never downloads by itself.
    @Published var updateDaily: Bool { didSet { defaults.set(updateDaily, forKey: "updateDailyCheck") } }
    /// Settings > Startup: say when there is a new version. Off until the user
    /// turns it on (NewVersionWatch); then only a link is shown.
    @Published var tellNewVersion: Bool {
        didSet {
            defaults.set(tellNewVersion, forKey: "tellNewVersion")
            tellNewVersionChanged()
        }
    }
    @Published var newVersion: NewVersion?
    var tellNewVersionChanged: () -> Void = {}
    /// The version the user put away with Later.
    var newVersionSeen: String? { defaults.string(forKey: "newVersionSeen") }
    func newVersionLater() {
        defaults.set(newVersion?.version, forKey: "newVersionSeen")
        newVersion = nil
    }
    /// Set by the update controller: one line in the popover when the daily check found a release.
    @Published var updateNote: String?
    /// Told after each brain start (updates: two failures in a row offer the previous version).
    var brainHealth: (Bool) -> Void = { _ in }
    /// The popover's "Download…" on the update note (set by the app delegate).
    var openUpdate: () -> Void = {}
    /// "Voice stays on this Mac": speech-to-text on a local Whisper server (README: Voice that stays on your Mac).
    @Published var voiceLocal: Bool { didSet { defaults.set(voiceLocal, forKey: "voiceLocal") } }
    /// Spoken language, ISO 639-1 ("" = detect).
    @Published var voiceLanguage: String {
        didSet {
            defaults.set(voiceLanguage, forKey: "voiceLanguage")
            if voiceLanguage != oldValue { prepareDictation(); if wakeOn { updateWake() } }
        }
    }
    /// Names and words speech gets wrong, with commas between.
    @Published var speechWords: String {
        didSet {
            defaults.set(speechWords, forKey: "speechWords")
            if speechWords != oldValue { prepareDictation() }
        }
    }
    /// How much pointer motion counts as "you took control" in Drive and Dry-run.
    @Published var pointerTolerance: PointerTolerance {
        didSet {
            defaults.set(pointerTolerance.rawValue, forKey: "pointerTolerance")
            if pointerTolerance != oldValue, session != nil { connect() }  // the input tap reads it at session start
        }
    }

    // Spoken replies (Settings > Voice). Applied to the next session.
    @Published var voiceOn: Bool { didSet { defaults.set(voiceOn, forKey: "voiceOn"); speechChanged() } }
    @Published var voiceName: String { didSet { defaults.set(voiceName, forKey: "voiceName"); speechChanged() } }
    @Published var voiceRate: Double { didSet { defaults.set(voiceRate, forKey: "voiceRate"); speechChanged() } }

    /// The Live model's voice plays only with Speak replies on (opt-in, off by
    /// default) and never in a quiet session. Never while `OpenPA.liveVoiceOutput`
    /// is off: Live then replies in text.
    var liveVoice: Bool { OpenPA.liveVoiceOutput && voiceOn && !quietSessions }

    var speechSettings: SpeechSettings {
        SpeechSettings(enabled: voiceOn, voice: voiceName.isEmpty ? nil : voiceName, rate: voiceRate)
    }

    /// The running session keeps its engine; swap it for the new settings.
    func speechChanged() {
        session?.speakLive = liveVoice
        session?.setSpeech(quietSessions ? nil : speechSettings)
    }

    /// "Play a test reply" (onboarding and Settings > Voice): one fixed line in
    /// the picked voice. No microphone, no brain, nothing sent.
    static let testReplyText = "Hi, I'm Open PA. Hold the talk keys and tell me what to do."
    var testVoice: SpeechEngine?

    func playTestReply(_ text: String = AppState.testReplyText) {
        testVoice?.stop()
        var s = speechSettings
        s.enabled = true
        testVoice = Speech.make(s)
        testVoice?.speak(text)
    }

    /// Opens onboarding again (Settings > General). Set by the app delegate.
    var runOnboarding: () -> Void = {}

    /// Shortcuts, microphone and memory (one JSON value in UserDefaults).
    @Published var companion: CompanionSettings {
        didSet {
            companion.save(to: defaults)
            if companion.talk != oldValue.talk {
                defaults.set(true, forKey: CompanionSettings.talkMovedKey)
            }
            if companion.talk != oldValue.talk || companion.stop != oldValue.stop || companion.open != oldValue.open || companion.undo != oldValue.undo
                || companion.dictate != oldValue.dictate {
                shortcutsChanged?()
            }
            if companion.memoryEnabled != oldValue.memoryEnabled { sendMemory() }
        }
    }
    /// Set by the app delegate: re-register the global shortcuts.
    var shortcutsChanged: (() -> Void)?
    /// A shortcut another app or macOS already holds, in plain words.
    @Published var shortcutNote: String?
    /// Why the open shortcut does not work on this Mac (set when shortcuts
    /// are registered); nil when it works. Settings and onboarding show it.
    @Published var openShortcutNote: String?
    /// The open shortcut, only when it works on this Mac.
    var workingOpenShortcut: Shortcut? { openShortcutNote == nil ? companion.open : nil }
    /// Why the undo shortcut does not work on this Mac; nil when it works.
    @Published var dictateShortcutNote: String?
    @Published var undoShortcutNote: String? { didSet { receipts.keys = workingUndoShortcut?.display } }
    var workingUndoShortcut: Shortcut? { undoShortcutNote == nil ? companion.undo : nil }
    /// Set on the launch where a saved ⌃Space was changed to ⌃⇧Space.
    @Published var talkMovedNote: String?
    /// The latest answer Open PA gave in words (Copy / Insert).
    @Published var answer: String?
    @Published var answerNote: String?
    /// The card holds what went wrong (an error, a lost connection), not an
    /// answer: it says so and offers no Insert.
    @Published var answerIsProblem = false
    /// Tries the brain again by itself after the connection drops.
    let reconnectPolicy = ReconnectPolicy()
    /// The try in progress after a drop; 0 when connected or not recovering.
    private(set) var reconnectAttempt = 0
    private var reconnectWork: DispatchWorkItem?
    let memory: MemoryStore
    let loginItem: LaunchAtLogin
    let microphones: AudioInputListing
    var pasteboard: PasteboardWriting = SystemPasteboard()

    @Published var status: ConnectionStatus = .off
    @Published var label: BuddyState = .idle
    @Published var tasks: [TaskRecord] = []
    @Published var draft = ""
    @Published var listening = false {
        didSet { if !listening, oldValue, wakeOn { updateWake() } }
    }
    /// Saved logins (AppState+Logins.swift): site and user name, never a password.
    @Published var logins: [SavedLogin] = []
    @Published var loginAsk: LoginAsk?
    var loginStore = LoginStore()
    var loginFiller = LoginFiller()
    var confirmOwner: (String) async -> Bool = LoginOwner.confirm
    /// Hands-free (AppState+Wake.swift): turned on, and the microphone open for it.
    @Published var wakeOn = false
    @Published var wakeListening = false
    @Published var wakeNote: String?
    var wake: WakeListener?
    /// Its own microphone, so that push to talk never waits for it.
    var wakeMicrophone: () -> any MicrophoneStreaming = { MicStreamer() }
    @Published var live = false
    @Published var liveDetail: String?
    /// A task waits for the user's Continue: the screen was locked while it ran.
    @Published var taskPaused = false
    var lockWatch: LockWatch?
    /// Why the last Live start failed, from the brain's live.state; shown
    /// under the Live switch until Live is turned on again.
    @Published var liveError: String?
    /// The brain said Live is on (live.state on=true) since the last start:
    /// a later on=false with an error is a dropped session, not a failed start.
    var liveRan = false
    /// The download whose model is still the user's latest speech choice.
    private var pendingSpeechChoice: UUID?

    /// Uses the model once it is here, unless the user chose something else
    /// or started Live meanwhile (freefall 3433).
    func downloadSpeechModel(_ id: String, using models: SpeechModels) {
        let choice = UUID()
        let started = models.install(id) { [weak self] in
            if let self, self.pendingSpeechChoice == choice { self.speechModel = id }
        }
        if started { pendingSpeechChoice = choice }
    }

    /// Who turns push to talk into text (`SpeechChoice`); "" = macOS on this Mac.
    @Published var speechModel: String {
        didSet {
            pendingSpeechChoice = nil
            guard speechModel != oldValue else { return }
            defaults.set(speechModel, forKey: "speechModel")
            if SpeechChoice.staysHere(speechModel) && live { endLive(notify: true) }
            ai.speechChoiceChanged()
            brainSettingsChanged()
            if wakeOn { updateWake() }
        }
    }
    @Published var liveProvider: String { didSet { defaults.set(liveProvider, forKey: "liveProvider"); if liveProvider != oldValue { aiKeysChanged() } } }
    /// One line about the brain: who runs it, or what went wrong, in plain words.
    @Published var brainNote: String?
    /// The ChatGPT plan: is the user's Codex CLI there and signed in (category only).
    @Published var chatgptSignIn: ChatGPTPlan.SignIn = .unchecked
    /// The onboarding page a first run left off on (`OnboardingStep.key`), so a
    /// relaunch (macOS asks to quit and reopen after Screen Recording) resumes there.
    var onboardingResumeStep: String? {
        get { defaults.string(forKey: "onboardingStep") }
        set { defaults.set(newValue, forKey: "onboardingStep") }
    }
    /// The first-run dry run: nil = not run, else what happened.
    @Published var demo: DemoState = .idle
    /// The first look (onboarding's first page): running now. While it is,
    /// sessions capture nothing and the brain gets no key.
    var firstLook = false
    @Published var firstLookState: DemoState = .idle
    /// What the demo did so far, one sentence for each step.
    @Published var firstLookLines: [String] = []
    /// Sentences that arrived and wait to be shown: the work takes
    /// milliseconds, reading takes longer.
    var firstLookWaiting: [String] = []
    /// How the demo ended, once every sentence was shown.
    var firstLookEnding: DemoState?
    var firstLookTurn = 0
    static let firstLookPace = 1.2
    static let firstLookPatience = 30.0
    /// Runs something later; tests call it at once.
    var later: (Double, @escaping () -> Void) -> Void = { s, run in DispatchQueue.main.asyncAfter(deadline: .now() + s, execute: run) }

    enum DemoState: Equatable { case idle, running, done(planned: Int, said: String), failed(String) }

    let defaults: UserDefaults
    let overlay = OverlayController()
    let brain = BrainProcess()
    /// Keychain read for the brain we start; `--self-test` reads nothing.
    var brainKeys: ([String]) -> [String: String] = { KeychainStore.keys(for: $0) }
    /// The account names saved in the Keychain (no values); `--self-test` lists none.
    var savedKeyAccounts: () -> [String] = { KeychainStore.accounts() }
    /// Is a key saved for this account (existence only); `--shot` answers without the Keychain.
    var keyIsSaved: (String) -> Bool = { AppState.keyPresence.has($0) }
    /// Keychain writes and the key check's one request; replaced in tests.
    var saveKey: (_ key: String, _ account: String) -> Bool = { KeychainStore.save($0, account: $1) }
    var deleteKey: (String) -> Void = { KeychainStore.delete(account: $0) }
    var sendKeyCheck: (URLRequest) async -> Int? = { request in
        let session = URLSession(configuration: .ephemeral)  // no cookies, no cache
        defer { session.finishTasksAndInvalidate() }
        guard let (_, response) = try? await session.data(for: request) else { return nil }
        return (response as? HTTPURLResponse)?.statusCode
    }
    /// Remembered for a few seconds: the popover's AI card asks on every redraw.
    static let keyPresence = KeyPresence(lookup: { KeychainStore.has(account: $0) })
    /// This app's own grants, read without prompting; replaced in tests.
    var readPermissions: () -> InputReadiness.Permissions = { PermissionsModel.current }
    /// `codex login status` into `chatgptSignIn`; replaced in tests (no process runs).
    lazy var checkCodexSignIn: (@escaping () -> Void) -> Void = { [unowned self] done in
        self.checkChatGPTPlan(then: done)
    }
    /// "Sign in with ChatGPT": where `codex login` stands.
    @Published var chatgptSigningIn: ChatGPTPlan.SignInProgress = .idle
    var cancelChatGPTSignIn: (() -> Void)?
    /// Runs `codex login`; replaced in tests (no process, no browser). Calls
    /// `page` with a sign-in link it printed and `done(exit code, timed out)`
    /// on the main queue; returns a cancel action.
    lazy var runCodexLogin: (CodexLaunch, @escaping (URL) -> Void, @escaping (Int32?, Bool) -> Void) -> () -> Void
        = { launch, page, done in AppState.codexLogin(launch, page: page, done: done) }
    /// Where `codex` is and what it runs with; nil when it is not installed. Replaced in tests.
    lazy var findCodex: () -> CodexLaunch? = { AppState.codexLaunch() }
    /// Restart our brain so its Codex app-server reads a new sign-in; replaced in tests.
    lazy var restartBrainForNewSignIn: () -> Void = { [unowned self] in
        brainSettingsChanged()
    }
    /// Writes what the app found for `openpa-client doctor`; replaced in tests so no file is written.
    var recordReadiness: (InputReadiness.Status) -> Void = { InputReadiness.write($0) }
    /// `--self-test` sessions: no screen capture (plain gray frames instead),
    /// no input tap, no pointer flight and no voice, so its dry run asks for no
    /// permission, records nothing, draws nothing on screen and stays silent.
    var quietSessions = false
    /// Accounts whose key our running brain has (names only).
    var keysGiven: Set<String> = []
    /// The keys changed while a task ran: the brain restarts when it ends.
    var restartForKeysWaits = false
    /// Live was allowed and turns on once the brain has written that down.
    var liveAfterYes = false
    /// Turns Live (and the microphone) on; replaced in tests.
    lazy var turnLiveOn: () -> Void = { [unowned self] in setLive(true) }
    var aiWatch: AnyCancellable?
    /// The open page of the Settings window.
    @Published var settingsPane: SettingsView.Pane? = .general
    /// The search in the History window, which stays open behind the command box.
    @Published var historyQuery = ""
    func clearHistorySearch() { historyQuery = "" }
    var pendingText: [PendingText] = []
    var forcedMode: InputMode?
    var session: ClientSession?
    /// The receipt card and the undo buttons.
    let receipts = ReceiptModel()
    let mic: any MicrophoneStreaming
    // Push to talk (AppState+Talk.swift).
    let talk = PushToTalk()
    /// macOS's own speech to text; nil in tests that do not set one.
    var dictation: Dictation?
    var talkWork: Task<Void, Never>?
    /// Text this app made of a push to talk, waiting for the brain.
    var heardWaiting: (heard: Heard, release: PushToTalk.Release)?
    /// The talk shortcut holds the microphone open (not the popover's button).
    var talkByKey = false
    var sawTalkKeyDown = false
    /// What is said is typed into the field in use, not run as a task.
    var dictating = false
    /// Typed words the app has not heard back about.
    var dictationPending = false
    /// Replaced in tests.
    var fieldMayBeSecure: () -> Bool = { Executor.frontFieldMayBeSecure() }
    /// The microphone changed or went away during this recording.
    var talkInterrupted = false
    /// Whether the talk key is down now; replaced in tests.
    lazy var talkKeyIsDown: () -> Bool = { [weak self] in
        guard let self else { return false }
        let held = self.dictating ? self.companion.dictate ?? self.companion.talk : self.companion.talk
        return CGEventSource.keyState(.combinedSessionState, key: CGKeyCode(held.keyCode))
    }
    /// What the last push to talk heard, shown in the command box.
    @Published var heard: SpeechHeard?
    /// "What can I say?" is open in the command box.
    @Published var showsExamples = false
    /// The text in the command box fixes what was heard.
    var correcting = false
    /// Ends "Undo that?" by itself. Replaceable in tests.
    var questionTimer: (Double, @escaping () -> Void) -> Void = { s, run in DispatchQueue.main.asyncAfter(deadline: .now() + s, execute: run) }
    var questionTurn = 0
    /// Opens the command box (set by the app delegate).
    var openCommandBox: () -> Void = {}
    var audioSeq: UInt32 = 0
    /// Monotonic clock for the microphone arrival watchdog; replaced in tests.
    var audioClock: () -> TimeInterval = { ProcessInfo.processInfo.systemUptime }
    /// Runs repeated audio arrival checks while capture is active; returns a
    /// cancel function. Replaced in tests so no timer runs.
    var startAudioWatch: (@escaping () -> Void) -> () -> Void = { tick in
        let timer = Timer.scheduledTimer(withTimeInterval: 0.25, repeats: true) { _ in tick() }
        return { timer.invalidate() }
    }
    private var audioWatch = MicrophoneAudioWatch()
    private let audioWatchLock = NSLock()
    private var stopAudioWatch: (() -> Void)?
    private var audioGeneration = 0
    /// The open microphone delivered sound (guarded by `audioWatchLock`).
    private var soundArrived = false
    private var audioWarningShowing = false
    static let noAudioWarning = "No microphone audio"
    /// The loudest sound of this recording, 0 below -50 dBFS (`AudioLevel`);
    /// nil when no level came (guarded by `audioWatchLock`).
    private var loudest: Double?
    var confirmStarted: [String: Date] = [:]
    /// The brain session task and command ids belong to (set on connect).
    var brainSession: String?
    /// Set once in init: see `saveHistory`.
    var persistsHistory = true

    /// `store`: where settings persist (default: `AppState.store`, read once here).
    init(store: UserDefaults = AppState.store, memory: MemoryStore = MemoryStore(),
         loginItem: LaunchAtLogin = LaunchAtLogin(), microphones: AudioInputListing = CoreAudioInputs(),
         mic: any MicrophoneStreaming = MicStreamer()) {
        self.defaults = store
        away = AwayNotice(store: store)
        self.memory = memory
        self.loginItem = loginItem
        self.microphones = microphones
        self.mic = mic
        dictation = store === AppState.store ? AppleDictation() : nil
        wakeOn = store.bool(forKey: "wakeWord")
        let d = store
        // Not ⌃Space on a Mac where macOS switches the input source on it: the
        // default, and a saved ⌃Space once (the popover says so). Sample and
        // self-test settings keep the plain default.
        var talkMoved = false
        if d === UserDefaults.standard {
            let loaded = CompanionSettings.load(from: d, symbolicHotKeys: AppState.symbolicHotKeys,
                                                keyboardSources: AppState.keyboardSources)
            companion = loaded.settings
            talkMoved = loaded.moved
        } else {
            companion = CompanionSettings.load(from: d)
        }
        // Drive is the default (DriveDefault): a picked mode stays, else Drive
        // once it is allowed, else Background. The chosen flag is saved now, so
        // a mode code saves later (Drive consent off) never reads as a pick.
        let storedMode = d.string(forKey: "mode")
        let picked = DriveDefault.chosen(flag: d.object(forKey: DriveDefault.chosenKey) as? Bool, storedMode: storedMode)
        d.set(picked, forKey: DriveDefault.chosenKey)
        modeChosen = picked
        driveStepShown = d.bool(forKey: DriveDefault.stepShownKey)
        mode = DriveDefault.startMode(stored: storedMode, chosen: picked, driveConsent: d.bool(forKey: "driveConsent"))
        brainURL = d.string(forKey: "brainURL") ?? OpenPA.defaultBrainURL
        allowedLANBrainHost = d.string(forKey: "allowedLANBrainHost")
        // An install from before the choice was always saved kept OpenAI
        // without saying so: its choice moves to the list too.
        // A new install has nothing to move.
        if !d.bool(forKey: AISettings.movedKey), d.string(forKey: "provider") == nil {
            let existing = d.bool(forKey: "onboarded")
                || ["model", "disclosureRecipients", "disclosureAccepted"].contains { d.object(forKey: $0) != nil }
            if existing { d.set("OpenAI", forKey: "provider") } else { d.set(true, forKey: AISettings.movedKey) }
        }
        ai = AISettings(defaults: d)
        driveConsent = d.bool(forKey: "driveConsent")
        confirmRisky = d.object(forKey: "confirmRisky") as? Bool ?? true
        routines = Self.loadRoutines(d)
        let storedCountdown = d.object(forKey: "countdown") as? Int ?? 3
        countdown = min(10, max(1, storedCountdown))
        showBuddy = d.object(forKey: "showBuddy") as? Bool ?? true
        followCursor = d.object(forKey: "followCursor") as? Bool ?? false
        speed = d.object(forKey: "speed") as? Double ?? 0.5
        letModelSeeOpenPA = d.bool(forKey: "seeOpenPA")
        let listed = PasswordManagers.load(d)
        PasswordManagers.list = listed
        neverTouch = listed.apps
        neverTouchUnreadable = listed.unreadable
        drawingOn = d.object(forKey: "drawingOn") as? Bool ?? true
        drawingsVisible = d.object(forKey: "drawingsVisible") as? Bool ?? true
        language = d.string(forKey: "language") ?? ""
        cursorSpeed = Theme.Buddy.Speed(rawValue: d.string(forKey: "cursorSpeed") ?? "") ?? .normal
        onboarded = d.bool(forKey: "onboarded")
        captureMode = CaptureMode(rawValue: d.string(forKey: "captureMode") ?? "") ?? .defaultMode
        privateApp = d.string(forKey: "privateApp") ?? ""
        consent = Disclosure.Consent()
        speechModel = SpeechChoice.saved(d.string(forKey: "speechModel"))
        liveProvider = LiveProviders.forApp(d.string(forKey: "liveProvider"))
        autoStartBrain = d.object(forKey: "autoStartBrain") as? Bool ?? true
        updateDaily = d.bool(forKey: "updateDailyCheck")  // off unless turned on
        tellNewVersion = d.bool(forKey: "tellNewVersion")  // off unless turned on
        voiceLocal = d.bool(forKey: "voiceLocal")
        voiceLanguage = d.string(forKey: "voiceLanguage") ?? ""
        speechWords = d.string(forKey: "speechWords") ?? ""
        // Answers are written on screen; speaking them is opt-in (off until turned on).
        voiceOn = d.object(forKey: "voiceOn") as? Bool ?? false
        voiceName = d.string(forKey: "voiceName") ?? ""
        voiceRate = d.object(forKey: "voiceRate") as? Double ?? 0.5
        pointerTolerance = PointerTolerance(rawValue: d.string(forKey: "pointerTolerance") ?? "") ?? .standard
        // Only the app's own store reads and writes the task history file: a
        // test's AppState never touches the user's history (public #1445).
        persistsHistory = store === AppState.store
        tasks = persistsHistory ? HistoryStore.load() : []
        // Before the set existed a plain flag was stored. An old `true`
        // counts as accepted for the current recipients (Live off): turning
        // Live on, or a new company, asks again.
        consent = Disclosure.Consent.load(stored: d.stringArray(forKey: "disclosureRecipients"),
                                          legacyAccepted: d.bool(forKey: "disclosureAccepted"),
                                          legacyRecipients: { self.recipients(includeLive: false) })
        if d.object(forKey: "disclosureAccepted") != nil {
            d.set(consent.stored, forKey: "disclosureRecipients")
            d.removeObject(forKey: "disclosureAccepted")
        }
        if talkMoved { talkMovedNote = SystemShortcuts.movedNote() }
        Theme.Buddy.speed = cursorSpeed  // didSet does not run in init
        if !language.isEmpty { speak() }
        overlay.drawing.setVisibleToModel(drawingsVisible)
        if !drawingOn { overlay.drawing.store.setPaused(true) }
        retireUnfinishedTasks()  // tasks left running at the last quit: the brain that ran them is gone
        wireAI()
    }

    /// macOS's own shortcut table and enabled keyboards (read-only preferences).
    static var symbolicHotKeys: [String: Any]? {
        UserDefaults(suiteName: "com.apple.symbolichotkeys")?.dictionary(forKey: "AppleSymbolicHotKeys")
    }
    static var keyboardSources: Int {
        SystemShortcuts.keyboardSources(
            UserDefaults(suiteName: "com.apple.HIToolbox")?.array(forKey: "AppleEnabledInputSources") as? [[String: Any]])
    }

    /// Voice flags for the brain we start (a brain someone else runs keeps its own).
    /// The voice is set to stay on this Mac: no company was picked in
    /// Settings > Voice. Live, which streams the mic, stays off.
    var voiceKeptLocal: Bool { voiceLocal || SpeechChoice.staysHere(speechModel) }
    var brainArguments: [String] { BrainLaunch.Voice(local: voiceLocal, language: voiceLanguage, model: speechModel).serveArguments }

    /// What the connected brain says about its speech-to-text
    /// (`session.created.voice_local`); nil before it says so or for an older brain.
    @Published var brainReportsVoiceLocal: Bool?
    /// The planner, safety check and speech-to-text the connected brain
    /// reported (`session.created`; speech-to-text only when it leaves the
    /// Mac). A brain the app did not start can use other companies than the
    /// settings say, so the disclosure names these too (public #1250).
    @Published var brainReportsSpecs: [String] = []
    /// The connected brain's speech-to-text, when it leaves the Mac.
    @Published var brainReportsSpeech: String?
    /// The connected brain runs on this Mac and says no frame or app text
    /// leaves it (`session.created.screen_local`); nil before it says so.
    @Published var brainReportsScreenLocal: Bool?

    /// True only when the connected brain reported that the voice stays on
    /// this Mac: what the disclosure says, and what drops the Live model's
    /// company from the recipients. The setting alone never counts.
    var voiceStaysLocal: Bool { BrainLaunch.Voice.staysLocal(brainReported: brainReportsVoiceLocal) }

    /// "Voice stays on this Mac" turned on or off: Live streams the microphone
    /// to its model, so turning it on ends Live; then restart our brain.
    func setVoiceLocal(_ on: Bool) {
        voiceLocal = on
        if on && live { endLive(notify: true) }
        brainSettingsChanged()
    }

    // MARK: - What leaves the Mac

    /// The AIs of the list that may get the screen. Empty for a brain the app
    /// did not start: it has its own list.
    var plannerReceivers: [String] { usesOwnBrain ? AIList.receivers(ai.list) : [] }

    /// Everyone the user allowed in the list: the AIs and the voice services.
    var listReceivers: [String] {
        plannerReceivers + (usesOwnBrain ? (ai.list?.voice ?? []).filter(\.accepted).map(\.receiver) : [])
    }

    /// The hosted service that turns push to talk into text: the one picked by
    /// name in Settings > Voice, or the one the user's own config file names.
    /// Nil when that happens on this Mac.
    var speechService: AIVoice? {
        guard usesOwnBrain, !voiceLocal else { return nil }
        if let picked = HostedSpeech.named(speechModel) { return ai.list?.voice.first { $0.id == picked.rowID } }
        guard speechModel == SpeechChoice.thisMac else { return nil }
        return ai.list?.voice.first { $0.job == "speech" && $0.in_use }
    }

    /// The voice services picked now (row ids). Live streams the microphone,
    /// so it is never one while the voice stays on this Mac.
    var pickedVoices: [String] {
        [speechService?.id, voiceKeptLocal ? nil : liveService?.id].compactMap { $0 }
    }

    /// The Live service in the list for the model picked in Settings > Voice.
    var liveService: AIVoice? {
        let id = AIList.liveID(LiveProviders.forApp(liveProvider))
        return ai.list?.voice.first { $0.id == id }
    }

    /// Who receives data: the AIs of the list, the Live model's company (only
    /// while Live is on), hosted speech the user allowed, a brain on another
    /// computer (it gets the frames), and whoever a brain the app did not
    /// start says it uses.
    func recipients(includeLive: Bool) -> [String] {
        let vendor = LiveProviders.forApp(liveProvider).split(separator: ":").first.map(String.init) ?? ""
        let live = includeLive ? (liveService?.receiver ?? Disclosure.company(vendor: vendor)) : nil
        let speech = voiceStaysLocal ? [] : [speechService].compactMap { $0 }.filter(\.accepted).map(\.receiver)
        var there: [String] = []
        if case .ok(let url) = brainURLCheck, let name = BrainLaunch.otherComputer(url) { there = [name] }
        return Disclosure.recipients(planner: there + plannerReceivers + speech, live: live, voiceLocal: voiceStaysLocal,
                                     brainSpecs: brainReportsSpecs, baseURL: { self.brainBaseURL(vendor: $0) })
    }

    /// The indicator names the voice alone (`Disclosure.onlyVoiceLeaves`).
    var onlyVoiceLeaves: Bool {
        Disclosure.onlyVoiceLeaves(recipients: recipients(includeLive: live), stt: brainReportsSpeech,
                                   screenLocal: brainReportsScreenLocal, live: live,
                                   baseURL: { self.brainBaseURL(vendor: $0) })
    }

    var brainConfigText: String? {
        let config = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".config/openpa/config.toml")
        return try? String(contentsOf: config, encoding: .utf8)
    }

    /// A vendor's custom base URL as the brain will read it (environment, then
    /// its config file); nil for the company's own API. The onboarding key
    /// check sends the key there, as the brain will.
    func brainBaseURL(vendor: String) -> String? {
        Disclosure.baseURL(vendor: vendor, env: ProcessInfo.processInfo.environment, configText: brainConfigText)
    }

    /// Who receives per-app notes (the planner only), named like the disclosure.
    var notesRecipient: String? {
        let r = usesOwnBrain ? AIList.receivers(ai.list) : brainReportsSpecs.prefix(1).compactMap { Disclosure.recipient(spec: $0) }
        return r.isEmpty ? nil : Disclosure.list(r)
    }

    var disclosureText: String {
        Disclosure.firstRun(recipients: shownRecipients, voiceLocal: voiceStaysLocal, memoryOn: companion.memoryEnabled)
    }

    /// The app Private mode shares, nil when none is picked.
    var sharedApp: String? { privateApp.isEmpty ? nil : privateApp }

    var menuBarActivity: MenuBarActivity {
        MenuBarActivity(label: status == .connected ? label : .idle, microphoneOpen: listening || live)
    }

    /// The streaming indicator line, while connected.
    var sendingText: String {
        Disclosure.indicator(capture: captureMode, targetApp: sharedApp, recipients: recipients(includeLive: live),
                             active: menuBarActivity.isActive, voiceLocal: voiceStaysLocal, voiceOnly: onlyVoiceLeaves)
    }

    /// Apps Private mode can share: running apps with a Dock icon, not Open PA.
    static func shareableApps() -> [String] {
        let own = ProcessInfo.processInfo.processIdentifier
        let names = NSWorkspace.shared.runningApplications
            .filter { $0.activationPolicy == .regular && $0.processIdentifier != own }
            .filter { !PasswordManagers.matches(bundleID: $0.bundleIdentifier, appName: $0.localizedName, title: nil) }
            .compactMap(\.localizedName)
        return Array(Set(names)).sorted { $0.localizedCaseInsensitiveCompare($1) == .orderedAscending }
    }

    /// A capture change takes effect on a fresh session.
    func captureChanged(_ changed: Bool) {
        guard changed, session != nil else { return }
        connect()
    }

    func acceptDisclosure() {
        let wanted = needsDisclosure  // something tried to connect before
        let liveWanted = wantsLive
        consent.accept(needsYes)
        needsDisclosure = false
        wantsLive = false
        if liveWanted, let service = liveService, usesOwnBrain, !service.accepted {
            // The brain keeps this yes; its answer turns Live on (aiListChanged).
            liveAfterYes = true
            ai.allow(service.id, receiver: service.receiver)
        } else if liveWanted {
            setLive(true)  // connects too when needed
        } else if wanted || !pendingText.isEmpty || demo == .running {
            connect()
        }
    }

    /// Shown under the disclosure when it comes back: the companies added
    /// since the user last agreed (nil on the first run).
    var disclosureNewLine: String? {
        consent.accepted == nil ? nil : Disclosure.newRecipientsLine(consent.unaccepted(needsYes))
    }

    var menuBarTitle: String {
        Disclosure.menuBarTitle(capture: captureMode, targetApp: sharedApp, recipients: recipients(includeLive: live),
                                active: menuBarActivity.isActive, voiceOnly: onlyVoiceLeaves)
    }

    /// What the session gets: a first look or practice run is always a dry run.
    var effectiveMode: InputMode {
        BrainLaunch.effectiveMode(requested: forcedMode ?? mode, driveConsent: driveConsent)
    }

    /// The brain URL as Settings > Models checks it (plain ws:// rules).
    var brainURLCheck: BrainLaunch.URLCheck {
        BrainLaunch.checkSessionURL(brainURL, allowedLANHost: allowedLANBrainHost)
    }

    /// Always visible in Settings > Models and the popover while the URL
    /// points away from this Mac: frames go to that machine. No token, key
    /// or query from the URL is in it.
    var remoteBrainNote: String? {
        guard case .ok(let url) = brainURLCheck else { return nil }
        return BrainLaunch.remoteNote(url)
    }

    /// The note for the session that is open now (the URL field may have
    /// been edited since): the popover shows it while connected.
    var connectedRemoteNote: String? {
        session.flatMap { BrainLaunch.remoteNote($0.config.brainURL) }
    }

    /// The LAN host Settings > Models may offer to allow for plain ws://.
    var lanHostAwaitingAllow: String? {
        if case .plainLANNotAllowed(let host) = brainURLCheck { return host }
        return nil
    }

    /// What to say when the app uses a brain it did not start.
    var externalBrainNote: String { BrainLaunch.externalBrainNote(brainURL: brainURL) }

    /// Checks this app's own permissions for a request, records what it found
    /// for `openpa-client doctor`, and returns the problem that stops the request.
    /// `--self-test` sessions use gray frames and ask for nothing, so nothing stops them.
    func checkReadiness(for input: InputReadiness.Input) -> InputReadiness.Problem? {
        let permissions = currentPermissions()
        recordStatus(permissions)
        guard !quietSessions else { return nil }
        return InputReadiness.blocking(permissions, for: input)
    }

    /// The grants macOS reports, plus whether this session's capture just
    /// delivered a real frame: the Screen Recording preflight can say no
    /// while capture works, and a frame is the better evidence.
    func currentPermissions(now: Date = Date()) -> InputReadiness.Permissions {
        var p = readPermissions()
        p.screenFramesSeen = InputReadiness.framesSeen(lastFrame: session?.lastScreenFrameAt, now: now)
        return p
    }

    /// Writes the status file `openpa-client doctor` reads (no keys, no text).
    func recordStatus(_ permissions: InputReadiness.Permissions? = nil) {
        let (provider, key) = activeForReport
        recordReadiness(InputReadiness.Status(checkedAt: Date(), appPath: Bundle.main.bundlePath,
                                              permissions: permissions ?? currentPermissions(), provider: provider,
                                              modelKey: key, talkShortcutProblem: shortcutNote))
    }

    /// The active task of this session. A record left "active" by an
    /// earlier session (the app or the brain quit mid-task) is history, not
    /// the current task, even while it is still among the newest 200.
    var current: TaskRecord? { TaskBook.activeIndex(session: brainSession, in: tasks).map { tasks[$0] } }
    var recent: [TaskRecord] { Array(tasks.filter { $0.state != "active" }.prefix(3)) }

    // MARK: - Session

    /// Writes the task history file, for the app's own store only (`persistsHistory`).
    private func saveHistory() {
        if persistsHistory { HistoryStore.save(tasks, session: brainSession) }
    }

    /// Tasks belong to one brain session and cannot resume on a new
    /// connection: when it ends (a reconnect, a mode change, a lost
    /// connection, or a new launch), an active or queued task is stopped
    /// instead of showing as running forever (public #1445).
    func retireUnfinishedTasks() {
        brainSession = nil
        var changed = false
        for i in tasks.indices where tasks[i].state == "active" || tasks[i].state == "queued" {
            tasks[i].state = "stopped"
            changed = true
        }
        if changed { saveHistory() }
    }

    /// Close the current session, if any, and retire its unfinished tasks.
    private func closeSession() {
        let old = session
        session = nil
        old?.close()
        retireUnfinishedTasks()
    }

    private var connectionAttempt = UUID()

    /// Start the local brain if needed (and allowed), then open the session.
    func connect() {
        reconnectWork?.cancel()  // a connect now replaces a scheduled retry
        reconnectWork = nil
        let attempt = UUID()
        connectionAttempt = attempt
        closeSession()
        brainReportsVoiceLocal = nil  // the next brain says for itself
        brainReportsSpecs = []
        brainReportsSpeech = nil
        brainReportsScreenLocal = nil
        // Nothing is captured or sent before the user accepted the disclosure.
        // The first look is the one exception: it captures nothing, its brain
        // gets no keys (OnboardingFlow.firstLookAllowed).
        guard disclosureAccepted || firstLook else {
            status = .off
            // No session until the answer: Live must not keep the mic open.
            if live { endLive(notify: false) }
            needsDisclosure = true
            showDisclosure()
            return
        }
        let check = brainURLCheck
        guard case .ok(let url) = check else {
            let why = BrainLaunch.refusal(check) ?? "Enter a valid ws:// or wss:// address in Settings > Models."
            status = .unreachable(why)
            brainNote = why
            failPending(why)
            endLiveWithoutSession()
            return
        }
        if firstLook, !OnboardingFlow.firstLookAllowed(autoStartBrain: autoStartBrain, brainURL: url.absoluteString,
                                                       sessionOpen: false) {
            status = .off
            failPending("The first look needs Open PA to start its own brain on this Mac (Settings > Models).")
            return
        }
        status = .connecting
        let local = BrainLaunch.localEndpoint(url.absoluteString) != nil
        guard autoStartBrain, local else {
            // Keys are never pushed to a brain we did not start. A brain on
            // another machine is always named, even while ours runs here.
            brainNote = brain.running && local ? nil : externalBrainNote
            guard brain.ownerConnection(for: url) != nil || mayUseOtherBrain(at: url) else {
                guard connectionAttempt == attempt else { return }
                let why = BrainLaunch.otherBrainRefusedNote
                reconnectAttempt = 0  // a no is final until the user tries again
                status = .unreachable(why)
                failPending(why)
                endLiveWithoutSession()
                return
            }
            guard connectionAttempt == attempt else { return }  // another connect while it asked
            openSession(at: url)
            return
        }
        brainNote = brain.running ? nil : "Starting the brain"
        ensureBrain(url.absoluteString) { [weak self] outcome in
            // A newer connect() owns the session now; this completion is stale.
            guard let self, self.connectionAttempt == attempt else { return }
            if case .failed = outcome { self.brainHealth(false) } else if outcome == .started { self.brainHealth(true) }
            switch outcome {
            case .started:
                self.brainNote = self.brain.movedNote  // nil unless another program held the port
                self.openAILink()
                self.openSession(at: url)
            case .alreadyRunning where !self.brain.running:
                // Something this app did not start holds the brain's port: it
                // could be another user's process or a sandboxed app, so it
                // gets no session. A brain the user runs
                // on purpose works with "Start the brain automatically" off.
                let why = BrainLaunch.foreignListenerNote(url: url.absoluteString)
                self.brainNote = why
                self.status = .unreachable(why)
                self.failPending(why)
                self.endLiveWithoutSession()
            case .alreadyRunning:
                self.brainNote = nil
                self.openAILink()
                self.openSession(at: url)
            case .failed(let why):
                self.brainNote = why
                self.status = .unreachable(why)
                self.failPending(why)
                self.endLiveWithoutSession()
                if self.reconnectAttempt > 0 { self.recover(after: why) }  // a retry that failed: the next one
            }
        }
    }

    /// Starts the brain we own (or finds one running), then calls `done` on
    /// the main queue; replaced in tests so no real brain starts.
    lazy var ensureBrain: (String, @escaping (BrainProcess.Outcome) -> Void) -> Void = { [unowned self] url, done in
        let accounts = self.brainAccounts
        self.keysGiven = Set(accounts.filter(self.keyIsSaved))
        self.restartForKeysWaits = false
        let read = self.brainKeys
        let name = BrainLaunch.Voice.wordsEnv, words = BrainLaunch.Voice.words(self.speechWords)
        self.brain.baseEnvironment[name] = words.isEmpty ? ProcessInfo.processInfo.environment[name] : words.joined(separator: ", ")
        self.brain.ensure(brainURL: url, arguments: self.brainArguments,
                          keys: { read(accounts) }, done: done)
    }

    /// No session can open (the brain did not start, for example after a
    /// mode change reconnected Live): Live turns off and closes the mic
    /// instead of showing Listening with audio going nowhere.
    private func endLiveWithoutSession() {
        guard live else { return }
        endLive(notify: false)
        overlay.model.showError("No brain to talk to: Live is off")
    }

    /// A key or a voice setting changed: restart the brain we started so it picks them up.
    func brainSettingsChanged() {
        // Before the first consent, and until the first onboarding is finished,
        // never connect: a session would capture before the permissions page.
        // Stop the brain instead; the AI settings page, while open, starts it
        // again with its keys, and so does the first connect. A practice run
        // has a session already and goes on below.
        let settingUp = consent.accepted == nil || (!onboarded && session == nil)
        if settingUp && !firstLook {
            if brainIsRunning() { stopOwnBrain { [self] in if ai.wanted { openAISettings() } } }
            return
        }
        switch BrainLaunch.settingsChange(brainRunning: brainIsRunning(), sessionOpen: session != nil) {
        case .nothing:
            // Nothing runs because the last connect stopped at the disclosure
            // and got no answer. A pick that changes the question connects
            // again: back to an accepted company starts the brain, another new
            // company is asked about. The same one (its key was saved) is not
            // asked about twice.
            if needsDisclosure, consent.unaccepted(needsYes) != disclosureAskedFor {
                needsDisclosure = false
                connect()
            }
        case .reconnect:
            connect()  // re-apply the effective mode
        case .restart:
            endSessionForBrainStop()
            stopOwnBrain { [self] in
                connect()
                if needsDisclosure, ai.wanted { openAISettings() }  // the page stays usable while it asks
            }
        }
    }

    /// Our brain is about to stop on purpose (a new model, key or sign-in):
    /// the session ends first, so the brain closing its socket does not read
    /// as a lost connection ("Lost the brain. Reconnecting", then "Back
    /// online", over a restart the user asked for). A brain that drops on its
    /// own still shows it.
    func endSessionForBrainStop() {
        guard session != nil else { return }
        closeSession()
        status = .connecting
    }

    /// Is the brain this app started running; replaced in tests.
    lazy var brainIsRunning: () -> Bool = { [unowned self] in self.brain.running }
    /// Stops the brain this app started, off the main thread, then calls
    /// `done` on the main thread; replaced in tests.
    lazy var stopOwnBrain: (_ done: @escaping () -> Void) -> Void = { [unowned self] done in
        let brain = self.brain
        DispatchQueue.global().async {
            brain.stop()
            DispatchQueue.main.async(execute: done)
        }
    }

    func failPending(_ why: String) {
        pendingText.removeAll()
        if !listening { dropTalk() }
        if firstLook {
            cancelFirstLook(why)
            return
        }
        if demo == .running {
            demo = .failed(why)
            forcedMode = nil  // the next session uses the mode the user picked
        }
    }

    /// The session settings for a brain at `url`. Nothing in them depends
    /// on where the brain is: Private mode (the window mask and crop) and the
    /// disclosure gate run on this Mac before any frame is sent, the same for
    /// a brain here, on the network or remote. openSession swaps in the
    /// address and owner token of the brain this app started.
    func sessionConfig(at url: URL) -> SessionConfig {
        var cfg = SessionConfig()
        cfg.brainURL = url
        cfg.mode = effectiveMode
        cfg.driveConsent = driveConsent
        cfg.captureMode = captureMode
        cfg.targetApp = captureMode == .app ? sharedApp : nil  // Private mode: input and capture stay in that app
        cfg.confirmations = confirmRisky
        cfg.confirmCountdown = Double(countdown)
        cfg.captureEnabled = disclosureAccepted
        cfg.pointerTolerance = pointerTolerance
        cfg.capture.includeOwnWindows = letModelSeeOpenPA
        cfg.drawingsVisible = drawingsVisible
        cfg.speakLive = liveVoice
        cfg.speech = speechSettings
        // Push to talk's last path: Apple's speech, on this Mac only.
        cfg.onDeviceSpeech = AppleOnDeviceSpeech(words: BrainLaunch.Voice.words(speechWords))
        cfg.onDeviceIsChosen = speechModel == SpeechChoice.thisMac && !voiceLocal
        cfg.speechLocale = speechLocale
        if quietSessions || firstLook {
            cfg = Self.withoutCapture(cfg, drawOnScreen: !quietSessions)
        }
        return cfg
    }

    func openSession(at url: URL) {
        closeSession()
        var cfg = sessionConfig(at: url)
        if let own = brain.ownerConnection(for: url) {
            // Only the brain this app started, at the address it bound.
            cfg.brainURL = own.url
            cfg.ownerToken = own.token
        } else if autoStartBrain, BrainLaunch.localEndpoint(url.absoluteString) != nil {
            // Auto-start on and a local address, but no brain of ours to prove
            // itself (it exited, or never started): never fall back to a
            // session without the proof.
            let why = BrainLaunch.ownBrainMissingNote
            brainNote = why
            status = .unreachable(why)
            failPending(why)
            endLiveWithoutSession()
            if reconnectAttempt > 0 { recover(after: why) }
            return
        }
        overlay.setVisibleToCapture(letModelSeeOpenPA)
        overlay.drawing.setVisibleToModel(drawingsVisible)
        let s = ClientSession(config: cfg, overlay: firstLook ? nil : overlay)  // the page itself shows the demo
        wire(s)
        status = .connecting
        session = s
        s.start()
    }

    /// What the app does with a session's events. Separate from opening it,
    /// so tests can drive a session that never connects anywhere.
    func wire(_ s: ClientSession) {
        let url = s.config.brainURL  // scrubbed from what the UI and the log show
        s.events.connected = { [weak self, weak s] created in
            guard let self, let s, self.session === s else { return }
            self.status = .connected
            self.receipts.connected(undo: created.undo == true)
            self.brainSession = created.session
            self.brainReportsVoiceLocal = created.voice_local
            // An older brain reports its planner and checker but not `stt`:
            // its speech-to-text is named as unknown unless the voice stays here.
            let reportsJobs = created.provider != nil || created.decider != nil
            let stt = created.voice_local == true
                ? nil : created.stt ?? (reportsJobs ? Disclosure.unknownSpeechSpec : nil)
            // The app's own brain runs the user's list (protocol/README.md):
            // its safety check stays on this Mac, and each AI and hosted voice
            // service needs a yes the brain checks itself. Only a brain
            // someone else started can use companies the list does not show.
            let own = s.config.ownerToken != nil && created.provider == AIList.spec
            self.brainReportsSpecs = own ? [] : [created.provider, created.decider, stt].compactMap { $0 }
            self.brainReportsSpeech = own ? nil : stt
            // The brain speaks of its own computer. Only one on this Mac can
            // say that the screen stays here: a remote one receives the frames.
            let brainIsHere = BrainLaunch.localEndpoint(s.config.brainURL.absoluteString) != nil
            self.brainReportsScreenLocal = brainIsHere ? created.screen_local : false
            // The brain sends screen, text or audio to a company the user
            // has not accepted (a hand-started brain with a key in its shell,
            // or a safety checker set outside the config file the app reads):
            // close before anything is sent, and ask with that company named.
            // Queued requests wait for the answer.
            // The first look comes before the consent: a brain this app
            // started and proved, with no key, in a session that sends nothing.
            guard self.disclosureAccepted || (self.firstLook && s.config.ownerToken != nil) else {
                s.close()
                self.session = nil
                self.status = .off
                if self.live { self.endLive(notify: false) }
                self.needsDisclosure = true
                self.showDisclosure()
                return
            }
            self.rememberedTaskIDs.removeAll()
            if !self.firstLook { self.sendMemory() }  // before any queued request, so its plan gets it
            let queued = self.pendingText
            self.pendingText.removeAll()
            queued.filter(self.stillRuns).forEach { self.session?.sendText($0.text, replay: $0.replay, corrects: $0.corrects, routine: $0.routine) }
            if self.firstLook {
                guard self.receipts.canStartDemo else { self.cancelFirstLook("This version of Open PA has no demo. You can go on."); return }
                self.receipts.startDemo()
            }
            self.attachTalk(to: s)  // what was said while the brain started
            if self.reconnectAttempt > 0 {  // back after a drop: say so
                self.reconnectAttempt = 0
                self.notify(.reconnected, state: .done)
            }
            // A reconnect keeps Live on, unless the voice now stays on this Mac.
            if !self.firstLook && self.live && !self.voiceKeptLocal && !self.voiceStaysLocal {
                self.liveRan = false
                s.startLive(provider: LiveProviders.forApp(self.liveProvider))
            } else if self.live {
                self.endLive(notify: false)
            }
        }
        s.events.disconnected = { [weak self, weak s] reason in
            // A session we closed on purpose (reconnect, demo) reports late; ignore it.
            guard let self, let s, self.session === s else { return }
            // Only a connection that was up, or a retry, recovers by itself:
            // a session refused before it opened (Drive without Input
            // Monitoring) would only fail again.
            let lost = self.status == .connected || self.reconnectAttempt > 0
            self.retireUnfinishedTasks()  // they cannot resume on a new connection
            let why = BrainLaunch.scrub(reason, url: url)  // shown in the UI: never a token from the URL
            self.status = .unreachable(why)
            self.receipts.disconnected()
            self.taskPaused = false
            self.failPending(why)
            if self.live { self.endLive(notify: false) }
            if lost { self.recover(after: why) }
            // Not the brain: say which switch Drive needs (public #2862).
            if why == InputReadiness.driveNeedsInputMonitoring {
                let problem = InputReadiness.inputMonitoring()
                self.notify(CompanionNotice(short: problem.short, full: problem.full), state: .error)
            }
        }
        s.events.liveState = { [weak self, weak s] l in
            guard let self, let s, self.session === s else { return }
            self.liveDetail = l.error ?? l.provider.map { "\($0.split(separator: ":").last ?? "") · \(Int((l.fps ?? 1).rounded())) fps" }
            if l.on { self.liveError = nil; self.liveRan = true }
            if !l.on && self.live {
                self.endLive(notify: false)  // clears liveDetail, so the reason is kept apart
                if let error = l.error, !error.isEmpty {
                    self.liveError = error
                    // A session that ran and then closed (the provider ended it
                    // after minutes of work) did start: say it stopped.
                    let short = error.hasPrefix("Live needs") ? "Live needs an API key"
                        : self.liveRan ? "Live stopped" : "Live did not start"
                    self.overlay.model.showError(short)
                }
            }
        }
        receipts.sendUndo = { [weak self] in self?.session?.requestUndo(task: $0) }
        receipts.sendPreview = { [weak self] in self?.session?.previewUndo() }
        receipts.sendAskedUndo = { [weak self] in self?.session?.requestUndo(task: $0, askOld: true) }
        receipts.sendKeep = { [weak self] in self?.session?.keepTask($0) }
        receipts.sendAgain = { [weak self] task in
            guard let self else { return }
            if let problem = self.checkReadiness(for: .typed) { return self.receipts.failed(problem.full) }
            self.session?.startAgain(task)
        }
        receipts.sendDemo = { [weak self] in self?.session?.startDemo() }
        receipts.sendStop = { [weak self] in self?.stop() }
        receipts.announce = { Announcer.shared.announce($0) }
        s.events.receipt = { [weak self, weak s] r in
            if let self, let s, self.session === s { self.receipts.received(r) }
        }
        s.events.undoReport = { [weak self, weak s] r in
            if let self, let s, self.session === s { self.receipts.received(r) }
        }
        s.events.undoRecover = { [weak self, weak s] tasks in
            if let self, let s, self.session === s { self.receipts.received(interrupted: tasks) }
        }
        s.startsAway = { LockWatch.isAway() }
        if let reminders = reminders.taker { s.reminders = reminders }
        s.routines = namedRoutines
        s.stopsAtQuestion = timedRoutine != nil
        s.events.stoppedAtQuestion = { [weak self, weak s] what in
            if let self, let s, self.session === s { self.routineAsked(what) }
        }
        s.events.taskHold = { [weak self, weak s] h in
            if let self, let s, self.session === s { self.held(h) }
        }
        s.events.heard = { [weak self, weak s] h in
            guard let self, let s, self.session === s else { return }
            self.showHeard(h)
        }
        s.events.say = { [weak self] text in
            if let self, self.firstLook { self.firstLookSaid(text); return }
            self?.demoSaid = text
            self?.showAnswer(text)
        }
        s.events.label = { [weak self] l in self?.label = BuddyState(label: l.label) }
        // The companion shows the brain's resting Listening only while the
        // mic is open; the stall stop (`checkMicrophoneAudio`) closes it too.
        s.microphoneOpen = { [weak self] in self.map { $0.listening || $0.live } ?? false }
        s.events.task = { [weak self, weak s] t in
            // Only the current, open session's tasks (public #1445): a late
            // update from a closed or dropped one would bring back a task
            // already marked stopped.
            guard let self, let s, self.session === s, self.brainSession != nil else { return }
            self.taskUpdated(t)
        }
        s.events.commandDone = { [weak self] c, out in
            if c.line.hasPrefix("type ") { self?.insertFinished(ok: out.ok, dryRun: c.mode == InputMode.dryRun.rawValue) }
            self?.commandDone(c, out)
        }
        s.events.error = { [weak self] e in
            if e.code == "providers" { self?.ai.refresh() }
            if ["undo", "demo"].contains(e.code) { self?.receipts.failed(e.message) }
            if self?.firstLook == true, ["demo", "bad_event"].contains(e.code) { self?.cancelFirstLook(e.message); return }
            if e.code == "insert" || e.code == "bad_event" { self?.insertFinished(ok: false, dryRun: false) }
            // The overlay shows the short line (ClientSession); when that
            // line could not say it all, the card has the whole reason.
            if let self, e.code == "audio", e.message == Self.nothingHeard, let quiet = self.quietMicrophone {
                self.notify(quiet, state: .error)
                return
            }
            let n = CompanionNotice.error(code: e.code, message: e.message)
            if n.full != n.short { self?.showProblem(n.full) }
        }
        s.events.notice = { [weak self] n in self?.showProblem(n.message) }
        s.events.clock = { [weak self] c in self?.clock(c) }
        s.events.log = { SessionLog.write($0, url: url) }
        // Drive: a line about to go to Open PA itself gives the keyboard back to this app first.
        s.appToGiveBack = { [weak self] in
            guard let self, let back = self.appBeforeBox,
                  ProcessIdentity.stillBound(back, current: self.processIdentity(back.pid)) else { return nil }
            return back.pid
        }
        s.closeCommandBox = { [weak self] in self?.closeCommandBox() }
    }

    /// `replay`: History's "Replay in Dry-run". The title may have been written
    /// by the model or the Live model, so the brain starts it as a model task
    /// (origin "model") and it never becomes a remembered task or preference.
    func ask(_ text: String, replay: Bool = false, routine: Bool = false) {
        if !routine, timedRoutine != nil { endTimedRoutine() }  // the user is here
        let t = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !t.isEmpty else { return }
        if !replay, !routine, LoginWords.asks(t) {  // stays in this app: the brain is not told
            draft = ""
            openLogins()
            return
        }
        // Name a missing permission now, instead of sending a request no frame can follow.
        if let problem = checkReadiness(for: .typed) {
            notify(CompanionNotice(short: problem.short, full: problem.full), state: .error)
            return  // the draft stays, so the request can be sent again once it is fixed
        }
        draft = ""  // before the wait below, which may put the request back
        let corrects = correcting && !replay
        correcting = false
        heard = nil
        // Drive: the app that was in front before the command box opened
        // gets the keyboard back first, or the first key line goes to Open PA.
        let back = takeFocusReturn()
        // Drive, the box a non-activating panel with the keyboard: the
        // user's app is still in front, but keys would type into the box.
        let releaseBox = back == nil && boxKeepsKeyboard()
        if releaseBox { closeCommandBox() }
        if let session, status == .connected, disclosureAccepted {
            if releaseBox {
                sendAsk(session, PendingText(text: t, replay: replay, corrects: corrects, routine: routine))  // after a state report with the app's own focus
            } else if let back {
                let stoppedBefore = session.stopped
                returnFocus(to: back) { [weak self, weak session] in
                    guard let self else { return }
                    guard let session, self.session === session else {
                        // A new session meanwhile: it gets the ask the usual way, never dropped.
                        self.pendingText.append(PendingText(text: t, replay: replay, corrects: corrects, routine: routine))
                        if self.status != .connecting { self.connect() }
                        return
                    }
                    // Stopped (Esc twice) during the wait: sending would start it again.
                    // The request goes back into the field instead.
                    if session.stopped && !stoppedBefore {
                        if self.draft.isEmpty { self.draft = t }
                        return
                    }
                    self.sendAsk(session, PendingText(text: t, replay: replay, corrects: corrects, routine: routine))
                }
            } else {
                session.sendText(t, replay: replay, corrects: corrects, routine: routine)  // also resumes input after a stop
            }
        } else {
            if let back { returnFocus(to: back) {} }
            // Sent once the session is up (the brain may take a few seconds to start).
            pendingText.append(PendingText(text: t, replay: replay, corrects: corrects, routine: routine,
                                           due: routine && timedRoutine != nil ? now() : nil))
            if status != .connecting { connect() }
        }
    }

    /// The command box opened but macOS did not give Open PA the keyboard
    /// (another app kept it), so typing would go to that app: say so.
    func keyboardMissed() {
        SessionLog.write("command box open without the keyboard (another app kept it)")
        notify(CompanionNotice(short: "Typing is not reaching Open PA",
                               full: "The app in front kept the keyboard. Click the Open PA box, then type."),
               state: .error)
    }

    // MARK: - Drive: the keyboard goes back after an ask

    /// The last app other than Open PA that became active, bound to that
    /// process instance: the app the user was in before Open PA took the
    /// keyboard (the command box, a click back into its floating window, a
    /// reopen from Finder). In Drive an ask must give the keyboard back to it
    /// before the first action: every first key line went to Open PA.
    var appBeforeBox: ProcessIdentity?
    var frontmostPID: () -> pid_t? = { NSWorkspace.shared.frontmostApplication?.processIdentifier }
    var ownPID: pid_t = ProcessInfo.processInfo.processIdentifier
    var processIdentity: (pid_t) -> ProcessIdentity? = { ProcessIdentity.of($0) }
    var activateApp: (pid_t) -> Bool = { NSRunningApplication(processIdentifier: $0)?.activate() ?? false }
    /// Closes the command box, popover or floating window (set by the app delegate).
    var closeCommandBox: () -> Void = {}
    /// Sends an ask after a fresh state report, with focus read again in the
    /// app now in front. Replaced in tests.
    lazy var sendAsk: (ClientSession, PendingText) -> Void = { session, ask in
        session.reportStateNow { [weak session] in session?.sendText(ask.text, replay: ask.replay, corrects: ask.corrects, routine: ask.routine) }
    }
    /// How long the app may take to come forward, and how often it is checked.
    var focusReturnWait: TimeInterval = 1.0
    var focusReturnPoll: TimeInterval = 0.02
    lazy var focusReturnAfter: (TimeInterval, @escaping () -> Void) -> Void = { delay, run in
        DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: run)
    }
    var focusReturnClock: () -> Date = Date.init

    /// An app became active (NSWorkspace). Open PA itself is not noted.
    func appActivated(_ pid: pid_t) {
        guard pid != ownPID else { return }
        appBeforeBox = processIdentity(pid)
    }

    /// The command box is about to open: note the app in front, when it is
    /// not Open PA (a menu-bar click leaves it in front until then).
    func noteBoxOpening() {
        if let pid = frontmostPID() { appActivated(pid) }
    }

    /// The app to give the keyboard back to for this ask, or nil: only in
    /// Drive, and only while Open PA is the app in front (else the keys
    /// already go to the user's app).
    func takeFocusReturn() -> ProcessIdentity? {
        let mode = session?.config.mode ?? effectiveMode
        guard mode == .drive, frontmostPID() == ownPID else { return nil }
        return appBeforeBox
    }

    /// The command box (a non-activating panel) is the key window. Replaced in tests.
    var commandBoxHasKeyboard: () -> Bool = { CommandBoxKeyboard.shared.held }

    /// In Drive, the box must be closed before the ask runs: it has the
    /// keyboard while another app is in front, so the first key line would
    /// type into it. Closing it gives the keyboard back to that app.
    func boxKeepsKeyboard() -> Bool {
        let mode = session?.config.mode ?? effectiveMode
        return mode == .drive && commandBoxHasKeyboard()
    }

    /// Close the box and bring `back` forward, then call `then` once it is
    /// in front, or after `focusReturnWait` either way (the ask is never
    /// dropped). A process that quit, or another one on its pid, is not
    /// activated.
    func returnFocus(to back: ProcessIdentity, then: @escaping () -> Void) {
        closeCommandBox()
        guard ProcessIdentity.stillBound(back, current: processIdentity(back.pid)), activateApp(back.pid) else {
            then()
            return
        }
        let deadline = focusReturnClock().addingTimeInterval(focusReturnWait)
        func poll() {
            if frontmostPID() == back.pid || !(focusReturnClock() < deadline) {
                then()
                return
            }
            focusReturnAfter(focusReturnPoll) { poll() }
        }
        poll()
    }

    // MARK: - First-run dry run

    var demoSaid = ""
    var demoTaskID: String?

    /// A safe first run: a dry-run session (nothing is posted to any app) with
    /// the AI in use, once one is ready.
    func runDemo() {
        guard ai.active != nil else {
            demo = .failed("No AI is ready yet. Go back and set one up, or try \u{201C}\(Self.instantDemoText)\u{201D}, which needs none.")
            return
        }
        demo = .running
        demoInstant = false
        demoSaid = ""
        demoTaskID = nil
        forcedMode = .dryRun
        pendingText = ["Find the most obvious button on screen and say what it does. Dry run: do not change anything."]
        connect()
    }

    /// The first value moment, before any key: an instant command in a dry
    /// run. The brain matches "scroll down" before any model call, so it
    /// works with no model key and makes no network call.
    var demoInstant = false
    static let instantDemoText = "scroll down"

    func runInstantDemo() {
        demo = .running
        demoInstant = true
        demoSaid = ""
        demoTaskID = nil
        forcedMode = .dryRun
        pendingText = [PendingText(text: Self.instantDemoText)]
        connect()
    }

    // MARK: - First look (the first page, before the disclosure)

    /// Offered when the app can start its own brain on this Mac and nothing is connected.
    var firstLookAvailable: Bool {
        OnboardingFlow.firstLookAllowed(autoStartBrain: autoStartBrain, brainURL: brainURL, sessionOpen: session != nil)
    }

    /// Keychain accounts read for the brain we start: the keys of the AIs and
    /// voice services the user allowed (`AIList.keyAccounts`), and none during
    /// the first look.
    var brainAccounts: [String] { firstLook ? [] : AIList.keyAccounts(ai.list, voices: pickedVoices) }

    /// A session that captures nothing: plain gray frames, no input tap, no
    /// voice and no Keychain read. `drawOnScreen`: the companion may still
    /// show where it would act; the self-test draws nothing.
    static func withoutCapture(_ base: SessionConfig, drawOnScreen: Bool) -> SessionConfig {
        var cfg = base
        cfg.captureEnabled = false
        cfg.blankFrames = true
        cfg.inputTap = false
        cfg.flyToTargets = drawOnScreen && base.flyToTargets
        cfg.speakLive = false
        cfg.speech = nil  // silent: no spoken `say`
        cfg.onDeviceSpeech = nil
        return cfg
    }

    /// "See it work first": the brain makes a sample folder, tidies it and
    /// undoes it (`demo.start`), before any key, consent or permission. It
    /// touches only that folder and asks no AI.
    func runFirstLook() {
        guard firstLookAvailable, !firstLook else { return }
        firstLook = true
        firstLookState = .running
        firstLookLines = []
        firstLookWaiting = []
        firstLookEnding = nil
        firstLookTurn += 1
        let turn = firstLookTurn
        forcedMode = .dryRun
        later(Self.firstLookPatience) { [weak self] in
            if let self, self.firstLookTurn == turn { self.cancelFirstLook("The demo took too long. You can go on without it.") }
        }
        connect()
    }

    /// One step of the demo. The brain's last sentence comes after the
    /// receipt: then the work is over, and the page only has to show it.
    func firstLookSaid(_ text: String) {
        firstLookWaiting.append(text)
        if firstLookWaiting.count == 1 { showFirstLookStep(firstLookTurn) }
        guard let report = receipts.report, receipts.receipt?.task == report.task else { return }
        ai.wanted = true  // the next page needs this brain: keep it
        firstLookEnding = report.stopped ? .failed(text) : .done(planned: report.undone, said: text)
        endFirstLook()
        openAISettings()
    }

    private func showFirstLookStep(_ turn: Int) {
        guard turn == firstLookTurn, firstLookState == .running, let next = firstLookWaiting.first else { return }
        firstLookLines.append(next)
        later(Self.firstLookPace) { [weak self] in
            guard let self, turn == self.firstLookTurn, self.firstLookState == .running else { return }
            self.firstLookWaiting.removeFirst()
            if self.firstLookWaiting.isEmpty, let end = self.firstLookEnding {
                self.firstLookEnding = nil
                self.firstLookState = end
            } else {
                self.showFirstLookStep(turn)
            }
        }
    }

    /// Closes the first look's session, and stops its brain while the consent
    /// is not given, unless the AI settings are open. After the consent the
    /// next connect restarts the brain with its keys (BrainProcess.ensure).
    func endFirstLook() {
        receipts.disconnected()
        firstLook = false
        forcedMode = nil
        pendingText.removeAll()
        session?.close()
        session = nil
        status = .off
        brainReportsSpecs = []  // the demo brain's answers are not the next one's
        brainReportsSpeech = nil
        brainReportsVoiceLocal = nil
        brainReportsScreenLocal = nil
        if !disclosureAccepted && brainIsRunning() && !ai.wanted { stopOwnBrain {} }
        aiKeysChanged()  // a brain that stays gets its keys back
    }

    /// Called from task updates; finishes the demo and returns to the chosen mode.
    func demoProgress(_ t: TaskUpdated) {
        guard demo == .running else { return }
        if demoTaskID == nil { demoTaskID = t.task_id }
        guard t.task_id == demoTaskID, t.state == "done" || t.state == "stopped" else { return }
        let key = TaskBook.run(session: brainSession, task: t.task_id)
        let planned = tasks.first { $0.run == key }?.steps.count ?? 0
        demo = t.state == "done" ? .done(planned: planned, said: demoSaid)
            : .failed(t.notes?.last ?? "The dry run stopped before it finished.")
        forcedMode = nil
        connect()
    }

    func stop() {
        if demo == .running, !pendingText.isEmpty {
            // Not sent yet, so no "stopped" comes back for it (freefall 3117).
            failPending("Stopped before it started.")
            connectionAttempt = UUID()
            closeSession()
            status = .off
        }
        pendingText.removeAll()  // a request still waiting for the brain is dropped too
        if !listening { dropTalk() }
        session?.userStop()
        cancelFirstLook("Stopped before it finished.")
    }

    /// Ends a first look that did not finish (Stop, a mode change).
    func cancelFirstLook(_ why: String) {
        guard firstLook else { return }
        receipts.failed(why)
        firstLookState = .failed(why)
        endFirstLook()
    }

    // MARK: - Microphone audio arrival

    /// Starts the watchdog for one capture run and wires the mic callbacks to
    /// that run's generation, so a late callback from an earlier run is ignored.
    func beginAudioCapture(requiresLive: Bool) {
        audioWarningShowing = false
        soundArrived = false
        audioWatchLock.lock()
        audioGeneration &+= 1
        let gen = audioGeneration
        audioWatch.start(now: audioClock())
        loudest = nil
        audioWatchLock.unlock()
        mic.onLevel = { [weak self] lv in
            self?.audioWatchLock.withLock { if let self, self.audioGeneration == gen { self.loudest = max(self.loudest ?? 0, lv) } }
            DispatchQueue.main.async {
                guard let self, self.audioGeneration == gen else { return }
                self.overlay.model.setMicLevel(lv)
            }
        }
        mic.onChunk = { [weak self] c in
            guard let self else { return }
            self.audioWatchLock.lock()
            let current = self.audioGeneration
            self.audioWatchLock.unlock()
            guard current == gen else { return }
            if requiresLive && !self.live { return }
            if requiresLive { self.sendToBrain(c) } else { self.talk.keep(c) }
            self.noteAudio(gen, at: self.audioClock())
        }
        mic.chooseDevice = { [weak self] in self?.chosenMicrophone }
        mic.onInterrupt = { [weak self] what in
            guard let self, self.audioGeneration == gen else { return }
            self.microphoneInterrupted(what)
        }
        stopAudioWatch?()
        stopAudioWatch = startAudioWatch { [weak self] in self?.checkMicrophoneAudio() }
    }

    /// Nothing was heard because the microphone gave almost no sound: muted, or
    /// the wrong one. It names the one in use.
    var quietMicrophone: CompanionNotice? {
        guard audioWatchLock.withLock({ loudest }) == 0 else { return nil }
        let id = chosenMicrophone ?? microphones.defaultInput()
        let name = microphones.inputDevices().first { $0.id == id }?.name
        return CompanionNotice(short: "Your microphone is almost silent",
                               full: "\(name.map { "“\($0)”" } ?? "The microphone") picked up almost no sound. Check that it isn't muted, or pick another one in Settings > Voice.")
    }

    var microphoneHasSound: Bool { audioWatchLock.withLock { soundArrived } }

    func sendToBrain(_ chunk: Data) {
        audioSeq &+= 1
        session?.sendAudio(chunk, seq: audioSeq)
    }

    func endAudioCapture() {
        stopAudioWatch?()
        stopAudioWatch = nil
        audioWarningShowing = false
        audioWatchLock.lock()
        audioGeneration &+= 1
        audioWatch.stop()
        audioWatchLock.unlock()
        overlay.model.setMicLevel(0)
    }

    private func noteAudio(_ gen: Int, at t: TimeInterval) {
        audioWatchLock.lock()
        let recovered = gen == audioGeneration ? audioWatch.pcm(now: t) : false
        let first = gen == audioGeneration && !soundArrived
        if first { soundArrived = true }
        audioWatchLock.unlock()
        guard recovered || first else { return }
        let show = { [weak self] in
            guard let self, self.audioGeneration == gen else { return }
            if first { self.microphoneHears() }
            if recovered { self.clearAudioWarning() }
        }
        if Thread.isMainThread { show() } else { DispatchQueue.main.async(execute: show) }
    }

    /// The pill may show the warning, or Idle once the overlay's 4 s error
    /// reset ran, or Listening: in any of these the mic is the news.
    /// Never over a pending confirmation (leaving Waiting answers it no) or
    /// the agent's own Thinking or Working.
    private var pillShowsMicState: Bool {
        let m = overlay.model
        return m.state == .idle || m.state == .listening || (m.state == .error && m.labelText == Self.noAudioWarning)
    }

    private func clearAudioWarning() {
        guard audioWarningShowing else { return }
        audioWarningShowing = false
        if listening || live, pillShowsMicState {
            overlay.model.set(state: .listening)
        }
    }

    /// No PCM for this long (the warning came at `MicrophoneAudioWatch`'s
    /// 2 s, then 10 s more): the capture is stopped, with a clear message.
    static let micStopAfter: TimeInterval = MicrophoneAudioWatch.defaultTimeout + 10
    static let liveMicStopped = "Microphone stopped: Live is off"
    static let talkMicStopped = "Microphone stopped: no sound"

    /// Called while capture is active: warns once no PCM arrived for the
    /// watchdog's timeout, keeps the warning on the pill while the stall goes
    /// on (the overlay clears errors after 4 s), and after `micStopAfter`
    /// without PCM stops: Live ends, push to talk stops listening. Quiet
    /// audio still delivers PCM, so it stays healthy.
    func checkMicrophoneAudio() {
        guard listening || live else { return }
        if listening, keyUpWasMissed() || talk.tooLong {
            let long = talk.tooLong
            stopListening()
            if long { overlay.model.showError(Self.talkTooLong) }
            return
        }
        let now = audioClock()
        audioWatchLock.lock()
        let stalled = audioWatch.check(now: now)
        let stalledFor = audioWatch.stalledFor(now: now)
        audioWatchLock.unlock()
        if let stalledFor, stalledFor >= Self.micStopAfter {
            if live {
                endLive(notify: true)
                overlay.model.showError(Self.liveMicStopped)
            } else {
                stopListening()
                overlay.model.showError(Self.talkMicStopped)
            }
            return
        }
        // The first warning too waits for a free pill: over Waiting it would
        // answer the pending confirmation no. Once the pill is free, the next
        // check shows it (audioWarningShowing is set either way).
        if stalled {
            audioWarningShowing = true
            mic.reopen()  // a device that went quiet without macOS saying so
            guard listening || live else { return }
        }
        if audioWarningShowing, stalledFor != nil, pillShowsMicState, overlay.model.labelText != Self.noAudioWarning {
            overlay.model.showError(Self.noAudioWarning)
        }
    }

    // MARK: - Live

    /// Live on: the mic streams continuously to the live model, which watches
    /// the screen and acts through the same safety gate and modes.
    func setLive(_ on: Bool) {
        if on == live { return }
        liveError = nil
        if !on { wantsLive = false; endLive(notify: true); return }
        // Live streams the mic to its model: refused while the voice stays on
        // this Mac (the brain refuses it too), before asking for any consent.
        if voiceKeptLocal || voiceStaysLocal {
            wantsLive = false
            notify(.liveRefused(speech: speechModel, whisperServer: voiceLocal), state: .error)
            return
        }
        // The Live model's company must be in what the user accepted; if it
        // is new, ask first (accepting turns Live on). No audio or frame before.
        let service = usesOwnBrain ? liveService : nil
        let known = listReceivers
        guard consent.covers(recipients(includeLive: true).filter { !known.contains($0) }), service?.accepted != false else {
            wantsLive = true
            needsDisclosure = true
            showDisclosure()
            return
        }
        if listening { stopListening() }
        mic.deviceID = chosenMicrophone
        beginAudioCapture(requiresLive: true)
        do { try mic.start() } catch {
            endAudioCapture()
            overlay.model.showError(Self.micProblem(error))
            return
        }
        pendingSpeechChoice = nil
        live = true
        liveDetail = "Starting"
        liveRan = false
        if let session, status == .connected { session.startLive(provider: LiveProviders.forApp(liveProvider)) } else if status != .connecting { connect() }
        overlay.model.set(state: .listening, text: soundArrived ? nil : Self.openingMic)
    }

    /// Nobody the user knows of is at a locked Mac, or at one another user
    /// took over: the microphone closes, Live stays off until it is turned on
    /// again, and a running task pauses until the user presses Continue.
    func watchLock(_ locks: NotificationCenter = DistributedNotificationCenter.default(),
                   _ users: NotificationCenter = NSWorkspace.shared.notificationCenter) {
        lockWatch = LockWatch(locks: locks, users: users) { [weak self] away in
            MainActor.assumeIsolated { self?.userLeft(away) }
        }
    }

    func userLeft(_ away: Bool) {
        session?.setAway(away)  // first: nothing said or shown after it goes out
        self.away.lock(away, working: taskPaused || TaskBook.activeIndex(session: brainSession, in: tasks) != nil)
        if away { loginAsk = nil }
        if away {  // at once: macOS may not say "locked" yet when it is asked again
            wake?.stop()
            wakeListening = false
        } else if wakeOn { updateWake() }
        guard away else { return }
        if listening {
            mic.stop()
            endAudioCapture()
            listening = false
            talkInterrupted = false
            overlay.model.set(state: .idle)
        }
        dropTalk()
        guard live else { return }
        setLive(false)
        overlay.model.showError(Self.liveLocked)
    }

    /// A task waits because the screen was locked: the command box, the menu
    /// and the pill say so, with Continue and Stop.
    func held(_ state: TaskHold.State) {
        taskPaused = state == .paused
        if taskPaused { overlay.model.set(state: .paused, text: Self.pausedByLock) }
    }

    func continueTask() {
        guard taskPaused else { return }
        taskPaused = false
        overlay.model.set(state: .thinking)
        session?.continueTask()
    }

    static let pausedByLock = "Paused. Press Continue in Open PA"
    static let liveLocked = "Live is off: the Mac was locked"

    func endLive(notify: Bool) {
        guard live else { return }
        live = false
        liveDetail = nil
        mic.stop()
        endAudioCapture()
        if notify { session?.stopLive() }
        overlay.model.set(state: .idle)
    }

    // MARK: - Companion: microphone, answer, memory

    /// The saved microphone when it is connected; nil = system default.
    var chosenMicrophone: UInt32? {
        guard companion.microphoneUID != nil else { return nil }
        return MicrophoneChoice.resolve(uid: companion.microphoneUID, in: microphones.inputDevices())?.id
    }

    func showAnswer(_ text: String) {
        let t = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !t.isEmpty, forcedMode == nil else { return }  // the first-run dry run shows its own result
        answer = t
        answerNote = nil
        answerIsProblem = false
    }

    /// What went wrong, in full, in the answer card ("What happened").
    func showProblem(_ text: String) {
        let t = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !t.isEmpty else { return }
        answer = t
        answerNote = nil
        answerIsProblem = true
    }

    /// The companion says it in a few words (40 characters at most), the
    /// bubble next to it and the card say it in full.
    func notify(_ n: CompanionNotice, state: BuddyState) {
        overlay.model.set(state: state, text: n.short)
        overlay.model.say(n.full)
        showProblem(n.full)
    }

    /// The connection dropped: say so, and try again by itself on the
    /// policy's schedule. After the last try it says it gave up, and the
    /// next request (or Settings) tries again.
    func recover(after why: String) {
        guard disclosureAccepted else {
            reconnectAttempt = 0
            return
        }
        reconnectAttempt += 1
        guard let delay = reconnectPolicy.delay(before: reconnectAttempt) else {
            reconnectAttempt = 0
            notify(.gaveUp(reason: why, tries: reconnectPolicy.tries), state: .error)
            return
        }
        notify(.reconnecting(reason: why, attempt: reconnectAttempt, of: reconnectPolicy.tries), state: .error)
        let work = DispatchWorkItem { [weak self] in
            guard let self, self.reconnectAttempt > 0 else { return }
            self.connect()
        }
        reconnectWork = work
        scheduleReconnect(delay, work)
    }

    /// Runs a retry after its delay; replaced in tests so it runs at once.
    lazy var scheduleReconnect: (Double, DispatchWorkItem) -> Void = { delay, work in
        DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: work)
    }

    func copyAnswer() {
        guard let answer else { return }
        answerNote = AnswerActions.copy(answer, to: pasteboard) ? "Copied" : "Could not copy"
    }

    /// Type the answer into the focused field of the app the user was in.
    /// The brain runs it as a `type` command through the safety gate, in the
    /// current mode (Dry run only shows it). The popover closes first so
    /// focus goes back to that app.
    func insertAnswer(after delay: TimeInterval = 0.35) {
        guard let answer else { return }
        guard let session, status == .connected else {
            answerNote = "Not connected to the brain."
            return
        }
        NSApp.deactivate()
        DispatchQueue.main.asyncAfter(deadline: .now() + delay) { [weak self] in
            guard let self, self.session === session else { return }
            self.insertPending = session.insertAnswer(answer)
            self.answerNote = self.insertPending ? "Inserting" : "Nothing to insert"
        }
    }

    /// An Insert waits for its `type` command or for the brain's error.
    var insertPending = false

    func insertFinished(ok: Bool, dryRun: Bool) {
        if dictationPending {
            dictationPending = false
            return dictationFinished(ok: ok, dryRun: dryRun)
        }
        guard insertPending else { return }
        insertPending = false
        answerNote = !ok ? "Insert did not run" : dryRun ? "Dry run: planned, nothing typed" : "Inserted"
    }

    /// Task ids of this session already in memory (ids restart per brain session).
    var rememberedTaskIDs = Set<String>()

    func remember(task: String) {
        memory.record(task: task)
        sendMemory()
        objectWillChange.send()  // an open Settings pane shows it now (freefall 3116)
    }

    /// The planner context for the brain: the memory when on, else "".
    var memoryContext: String { companion.memoryEnabled ? memory.context() : "" }

    func sendMemory() {
        guard status == .connected else { return }
        session?.setMemory(memoryContext)
    }

    func clearMemory() {
        try? memory.clear()
        sendMemory()
        objectWillChange.send()
    }

    // MARK: - Task bookkeeping

    func taskUpdated(_ t: TaskUpdated) {
        if t.state == "active" {
            receipts.taskStarted()
            routineOffer = nil
        } else if t.state == "done" || t.state == "stopped" {
            if timedRoutine != nil { endTimedRoutine() }
            if let plan = t.routine, forcedMode == nil { routineOffer = plan }
        }
        let before = tasks.first { $0.run == TaskBook.run(session: brainSession, task: t.task_id) }?.state
        TaskBook.update(t, session: brainSession, mode: (session?.config.mode ?? effectiveMode).rawValue, in: &tasks)
        // Task ids restart with each brain session; this set is cleared on connect.
        if MemoryPolicy.remembers(t, memoryOn: companion.memoryEnabled, firstRun: forcedMode != nil),
           rememberedTaskIDs.insert(t.task_id).inserted {
            remember(task: t.title)
        }
        saveHistory()
        demoProgress(t)
        if t.state == "done" || t.state == "stopped" { aiTaskEnded() }
        tellIfAway(t, changed: before != t.state)
    }

    private func tellIfAway(_ t: TaskUpdated, changed: Bool) {
        guard changed, forcedMode == nil else { return }
        if t.state == "active" { return away.clear() }
        guard t.state == "done" || t.state == "stopped" else { return }
        if t.needsAnswer { return away.tell(.needsAnswer) }
        // Not for each step of a list: only when nothing comes after it.
        let run = TaskBook.run(session: brainSession, task: "")
        guard !tasks.contains(where: { ["active", "queued"].contains($0.state) && $0.run?.hasPrefix(run) == true }) else { return }
        away.tell(.ended)
    }

    func questionShown() { if forcedMode == nil { away.tell(.needsAnswer) } }
    func questionOver() { away.clear() }

    func commandDone(_ c: WireCommand, _ out: ExecOutcome) {
        var s = Step(id: c.cmd_id, line: c.line, text: Step.words(for: c.line, dryRun: c.mode == InputMode.dryRun.rawValue || out.via == "dry-run"), status: out.ok ? .done : .failed, ok: out.ok, via: out.via,
                     error: out.ok ? nil : out.error)
        if let w = confirmStarted.removeValue(forKey: c.cmd_id) { s.waitedMs = Date().timeIntervalSince(w) * 1000 }
        TaskBook.record(s, session: brainSession, in: &tasks)
    }

    func clock(_ c: ClockReport) {
        guard let (i, j) = TaskBook.stepIndex(cmd: c.cmd_id, session: brainSession, in: tasks) else { return }
        tasks[i].steps[j].see = c.obs
        tasks[i].steps[j].send = c.net
        tasks[i].steps[j].think = c.inf
        tasks[i].steps[j].act = c.disp
        tasks[i].steps[j].app = c.app
        tasks[i].steps[j].check = c.fb
        saveHistory()
    }
}

extension Step {
    /// What history.json keeps of this step: a typed value only as its length
    /// ("Typed 12 chars"), never the text. The step on screen keeps the words
    /// until the app quits. Older files lose their typed text on the next save.
    /// The text this step typed, nil for any other step.
    var typedText: String? {
        switch CommandParser.parse(line)?.command {
        case .type(let t)?, .typeElement(_, let t)?: return t
        default: return nil
        }
    }

    var persisted: Step {
        let n: Int, prefix: String
        switch CommandParser.parse(line)?.command {
        case .type(let t)?: (n, prefix) = (t.unicodeScalars.count, "type")
        case .typeElement(let el, let t)?: (n, prefix) = (t.unicodeScalars.count, "type #\(el)")
        default: return self
        }
        var s = self
        let chars = n == 1 ? "char" : "chars"
        s.line = "\(prefix) [typed \(n) \(chars)]"
        s.text = "\(via == "dry-run" ? "Would type" : "Typed") \(n) \(chars)"
        return s
    }

    /// Plain words for a command line ("click 712 116" -> "Clicked"). A dry
    /// run clicks and types nothing, so it says "Would click" (freefall 1889).
    static func words(for line: String, dryRun: Bool = false) -> String {
        guard let c = CommandParser.parse(line)?.command else { return line }
        if dryRun {
            switch c {
            case .type(let t), .typeElement(_, let t): return "Would type \"\(t)\""
            case .click: return "Would click"
            case .double: return "Would double-click"
            case .press(let k): return "Would press \(k.joined(separator: "+"))"
            case .pressElement: return "Would press"
            case .scroll: return "Would scroll"
            case .drag: return "Would drag"
            case .move: return "Would move"
            case .focusElement: return "Would focus"
            case .open(let name): return "Would open \(name)"
            case .done(let t): return "Dry run, nothing was done." + (t.isEmpty ? "" : " \(t)")
            default: break  // these do happen: words, waits, drawings
            }
        }
        switch c {
        case .type(let t): return "Typed \"\(t)\""
        case .click: return "Clicked"
        case .double: return "Double-clicked"
        case .press(let k): return "Pressed \(k.joined(separator: "+"))"
        case .scroll: return "Scrolled"
        case .drag: return "Dragged"
        case .move: return "Moved"
        case .wait(let ms): return "Waited \(ms) ms"
        case .say(let t): return "Said \"\(t)\""
        case .done(let t): return t.isEmpty ? "Done" : t
        case .inspect: return "Looked closer"
        case .pressElement: return "Pressed"
        case .typeElement(_, let t): return "Typed \"\(t)\""
        case .focusElement: return "Focused"
        case .open(let name): return "Opened \(name)"
        case .pointAt(_, _, let l), .pointElement(_, let l): return l.isEmpty ? "Pointed" : "Pointed at \"\(l)\""
        case .draw(let d): return DrawWords.done(d)
        case .clearInk: return "Cleared the drawings"
        default: return line
        }
    }
}

enum HistoryStore {
    /// Off for `--self-test`: its dry run never reads or joins the user's history.
    static var enabled = true
    static var url: URL {
        let dir = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("Open PA")
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        return dir.appendingPathComponent("history.json")
    }
    static func load() -> [TaskRecord] {
        guard enabled, let d = try? Data(contentsOf: url) else { return [] }
        return (try? JSONDecoder().decode([TaskRecord].self, from: d)) ?? []
    }
    static func save(_ t: [TaskRecord], session: String?) {
        guard enabled else { return }
        if let d = encoded(t, session: session) {
            try? d.write(to: url, options: .atomic)
            try? FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: url.path)
        }
    }
    /// The file's bytes: the kept records, each typed value only as its length.
    static func encoded(_ t: [TaskRecord], session: String?) -> Data? {
        try? JSONEncoder().encode(TaskBook.retainingHistory(t, session: session).map(\.persisted))
    }
}

extension TaskRecord {
    /// What history.json and Copy log keep of this record: its steps' typed
    /// text as lengths, the values those steps typed scrubbed from its notes
    /// and from its other steps (a `done` or `say` line may quote one), and
    /// a request that was itself typing (the instant `type hello world`) as
    /// `type [typed 11 chars]`. A password or card number in the request is
    /// left out. Any other title stays as asked: Replay runs it again.
    var persisted: TaskRecord {
        let typed = steps.compactMap(\.typedText)
        var r = self
        r.steps = steps.map { s in
            guard s.typedText == nil else { return s.persisted }
            var kept = s
            kept.line = Self.scrub(s.line, values: typed)
            kept.text = Self.scrub(s.text, values: typed)
            return kept
        }
        r.notes = notes.map { Self.scrub($0, values: typed) }
        if let value = Self.typedRequest(title), typed.contains(value) {
            r.title = "\(title.split(separator: " ", maxSplits: 1)[0]) \(Self.length(value))"
        }
        r.title = SaidSecret.hide(r.title)
        r.notes = r.notes.map(SaidSecret.hide)
        return r
    }

    /// A title saved as a length, or without its secret: Replay has nothing to run.
    var titleIsRedacted: Bool { title.contains("[typed ") || title.contains(SaidSecret.mark) || title.contains("[redacted") }

    static func length(_ v: String) -> String {
        let n = v.unicodeScalars.count
        return "[typed \(n) \(n == 1 ? "char" : "chars")]"
    }

    /// `type X` / `write X` (X quoted or not): X, else nil.
    static func typedRequest(_ title: String) -> String? {
        let parts = title.trimmingCharacters(in: .whitespaces).split(separator: " ", maxSplits: 1)
        guard parts.count == 2, ["type", "write"].contains(parts[0].lowercased()) else { return nil }
        var rest = String(parts[1])
        if let f = rest.first, let l = rest.last, rest.count >= 2, "\"'“‘".contains(f), "\"'”’".contains(l) {
            rest = String(rest.dropFirst().dropLast())
        }
        return rest.isEmpty ? nil : rest
    }

    /// `s` with each value (3 characters or more, longest first) as its length.
    static func scrub(_ s: String, values: [String]) -> String {
        values.filter { $0.unicodeScalars.count >= 3 }.sorted { $0.count > $1.count }
            .reduce(s) { $0.replacingOccurrences(of: $1, with: length($1)) }
    }
}

/// Permission checks; none of these prompt.
final class PermissionsModel: ObservableObject {
    @Published var screen = CGPreflightScreenCaptureAccess()
    @Published var accessibility = AXIsProcessTrusted()
    // Microphone state lives in MicrophonePermission (OpenPAClient/Audio.swift).
    private var timer: Timer?

    func poll() {
        stopPolling()
        refresh()
        timer = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak self] _ in self?.refresh() }
    }
    func stopPolling() {
        timer?.invalidate()
        timer = nil
    }
    func refresh() {
        screen = CGPreflightScreenCaptureAccess()
        accessibility = AXIsProcessTrusted()
    }
    /// This app's grants as `InputReadiness` reads them (no prompt).
    static var current: InputReadiness.Permissions {
        let mic: InputReadiness.Microphone = switch AVCaptureDevice.authorizationStatus(for: .audio) {
        case .authorized: .allowed
        case .denied: .denied
        case .restricted: .restricted
        default: .notAsked
        }
        return InputReadiness.Permissions(screenRecording: CGPreflightScreenCaptureAccess(),
                                          accessibility: AXIsProcessTrusted(), microphone: mic,
                                          inputMonitoring: CGPreflightListenEventAccess())
    }
    /// Accessibility, Screen Recording and Microphone are all allowed (no prompt).
    static var allGranted: Bool {
        AXIsProcessTrusted() && CGPreflightScreenCaptureAccess()
            && AVCaptureDevice.authorizationStatus(for: .audio) == .authorized
    }
    static func open(_ pane: String) {
        // macOS lists an app under a privacy setting only after the app has asked for it.
        switch pane {
        case "Privacy_Microphone":
            if AVCaptureDevice.authorizationStatus(for: .audio) == .notDetermined {
                AVCaptureDevice.requestAccess(for: .audio) { _ in }
                return
            }
        case "Privacy_ScreenCapture":
            if !CGPreflightScreenCaptureAccess() { _ = CGRequestScreenCaptureAccess() }
        case "Privacy_Accessibility":
            if !AXIsProcessTrusted() {
                _ = AXIsProcessTrustedWithOptions(["AXTrustedCheckOptionPrompt": true] as CFDictionary)
            }
        default: break
        }
        if let u = URL(string: "x-apple.systempreferences:com.apple.preference.security?\(pane)") { NSWorkspace.shared.open(u) }
    }
}
