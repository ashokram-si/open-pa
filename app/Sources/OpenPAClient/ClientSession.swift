import AppKit
import Foundation
import OpenPACore

public struct SessionConfig {
    public var brainURL = URL(string: OpenPA.defaultBrainURL)!
    /// Background (acting, pointer untouched) by default; Dry-run on request.
    public var mode: InputMode = .background
    public var driveConsent = false
    /// The owner token of the brain the app started (BrainProcess), proved
    /// (never sent) in session.create so that brain honors the user's Drive
    /// consent, confirmations and Live provider, and required back from it
    /// before anything else leaves the app. nil for any other brain: there
    /// the brain's own settings decide and this client can only be stricter.
    public var ownerToken: String?
    public var targetApp: String?
    /// `screen` (default): stream the whole display. `app`: Private mode.
    public var captureMode: CaptureMode = .defaultMode
    /// Ask before sending, deleting, paying or entering credentials. Off: ask
    /// only before quitting an app or closing a window or tab.
    public var confirmations = true
    /// How long the confirmation pill waits before answering no. The brain's
    /// countdown is a backstop (it keeps the request open longer); Settings
    /// picks this shorter one. 10 matches the old hard cap.
    public var confirmCountdown: Double = 10
    public var capture = CaptureOptions()
    /// Private mode with a target app: frames, element tables, AX answers and
    /// the reported frontmost app stay limited to that app.
    public var isPrivate: Bool { captureMode.guardsFrames(targetApp: targetApp) }
    public var captureEnabled = true
    /// Without an overlay (openpa-client), confirmations are answered by this policy.
    public var autoConfirm: Bool? = nil
    public var staleMs: Double = 1500
    /// The companion flies to each pointer or element action. It flies
    /// alongside the action: the action never waits for it to land.
    public var flyToTargets = true
    /// Stop a running command when the user touches the mouse or keyboard.
    /// nil = by mode: on for drive and dry-run, off for background (the user
    /// keeps working while Open PA acts inside another app; Esc twice still
    /// stops everything).
    public var interruptOnUserInput: Bool? = nil
    /// Guide never acts, so the user's own clicks (following the pointer)
    /// never stop it.
    public var interruptsOnInput: Bool { interruptOnUserInput ?? (mode != .background && mode != .guide) }
    /// How much pointer motion counts as a takeover (Settings > Safety).
    /// Applies in Drive and Dry-run; Background keeps Standard.
    public var pointerTolerance: PointerTolerance = .standard
    public var takeoverTolerance: PointerTolerance { pointerTolerance.effective(for: mode) }
    /// Live mode: play the agent's voice (brain -> client PCM). Off for openpa-client.
    public var speakLive = false
    /// This client streams the microphone (the app). The command-line client
    /// streams none, so its overlay never shows Listening: Live sees the
    /// screen there but hears nothing (public #1182).
    public var sendsMicrophone = true
    /// Spoken `say` lines (Settings > Voice). nil = silent (openpa-client default).
    public var speech: SpeechSettings?
    /// Push to talk's last speech path (OnDeviceSpeech.swift): nil = none
    /// (openpa-client). The app passes Apple's on-device recognizer.
    public var onDeviceSpeech: OnDeviceRecognizer?
    /// The user picked speech on this Mac: using it is not news.
    public var onDeviceIsChosen = false
    /// The language Apple's on-device speech listens for.
    public var speechLocale: Locale = .current
    /// Install the listen-only takeover tap. Drive always installs it; only
    /// the app's `--self-test` (a dry run) turns it off, so the test never
    /// asks for Input Monitoring.
    public var inputTap = true
    /// With capture off: send a plain gray frame twice a second instead of
    /// the screen. Only the app's `--self-test` uses it, with the scripted
    /// Demo model (which never looks at the frame), so the test proves the
    /// brain and the session without recording anything.
    public var blankFrames = false
    /// The model sees its own drawings in the frames (Settings > Drawings,
    /// on by default). Full-screen capture only: Private mode frames never
    /// hold the drawing layer.
    public var drawingsVisible = true
    public init() {}
}

/// Where Guide showed something, in global points (for logs and tests).
public struct GuideMark: Equatable, Sendable {
    public var kind: String  // point | clear | a draw shape (box, circle, arrow, step, answer...)
    public var point: CGPoint?
    public var rect: CGRect?
    public var label: String?
    public init(kind: String, point: CGPoint? = nil, rect: CGRect? = nil, label: String? = nil) {
        self.kind = kind
        self.point = point
        self.rect = rect
        self.label = label
    }
}

/// What the UI (or openpa-client) hears about. All callbacks run on the main queue.
public struct SessionEvents {
    public var log: (LogLine) -> Void = { _ in }
    public var connected: (SessionCreated) -> Void = { _ in }
    public var disconnected: (String) -> Void = { _ in }
    public var label: (LabelUpdated) -> Void = { _ in }
    public var task: (TaskUpdated) -> Void = { _ in }
    public var clock: (ClockReport) -> Void = { _ in }
    public var say: (String) -> Void = { _ in }
    public var error: (ErrorEvent) -> Void = { _ in }
    /// The AI may run out before the task ends (`providers.notice`).
    public var notice: (ProvidersNotice) -> Void = { _ in }
    public var commandDone: (WireCommand, ExecOutcome) -> Void = { _, _ in }
    public var safety: (SafetyEvent, Bool) -> Void = { _, _ in }  // (event, finished)
    public var frame: (CapturedFrame) -> Void = { _ in }
    public var liveState: (LiveState) -> Void = { _ in }
    public var liveTranscript: (LiveTranscript) -> Void = { _ in }
    public var heard: (SpeechHeard) -> Void = { _ in }
    public var liveActivity: (LiveActivity) -> Void = { _ in }
    public var axQuery: (AXQuery, Int, Double) -> Void = { _, _, _ in }  // (query, elements, ms)
    /// A point or ink line was shown on the overlay.
    public var guide: (GuideMark) -> Void = { _ in }
    /// What a finished task changed; how an undo went; tasks a crash cut off.
    public var receipt: (Receipt) -> Void = { _ in }
    public var undoReport: (UndoReport) -> Void = { _ in }
    public var undoRecover: ([Receipt]) -> Void = { _ in }
    public var taskHold: (TaskHold.State) -> Void = { _ in }
    /// `stopsAtQuestion`: the question that ended the task.
    public var stoppedAtQuestion: (String) -> Void = { _ in }
    public init() {}
}

/// The client half of PROTOCOL.md: streams frames up, runs commands down,
/// acknowledges every line, NACKs on user input, releases held input on stop.
public final class ClientSession {
    public let config: SessionConfig
    /// Pill timeout, copied from `config` so Settings can change it on the
    /// session that is already open.
    public var confirmCountdown: Double
    /// Live voice playback, copied from `config` so turning spoken replies off
    /// in Settings silences the session that is already open.
    /// Always false while `OpenPA.liveVoiceOutput` is off: Live replies in text.
    public var speakLive: Bool {
        didSet {
            if !OpenPA.liveVoiceOutput { speakLive = false; return }  // never touches the lazy player
            if oldValue, !speakLive { voice?.flush() }
        }
    }
    public var events = SessionEvents()
    public let clock = SessionClock()
    public let executor: Executor
    public let connection: BrainConnection
    public let overlay: OverlayController?
    public private(set) var sessionID: String?
    public private(set) var busy = false
    public private(set) var stopped = false
    /// `close()` ran. Unlike `stopped`, which the user's Stop and Escape set
    /// too, it never clears.
    private(set) var closed = false
    private var planning = false
    private var takeoverPending = false
    var acceptsTakeover: Bool {
        config.interruptsOnInput && !takeoverPending && !stopped &&
            (planning || busy || !executor.held.isEmpty)
    }
    var capturer: ScreenCapturer?
    var tap: UserInputTap?
    /// Replaced in tests, so no real input tap is needed.
    var makeTap: (SessionClock) -> UserInputTap = { UserInputTap(clock: $0) }
    /// Drive's ask for post-event and Input Monitoring access (prompts at
    /// most once each, and only when the preflight says no). Replaceable in tests.
    var requestPostAccess: () -> Bool = { CGEventPoster.ensurePostAccess() }
    var requestListenAccess: () -> Bool = { UserInputTap.ensureListenAccess() }
    var history: FrameHistory
    var frames: [UInt32: Mapping] = [:]
    var latest: Mapping?
    /// Runs dry-run commands. Internal so tests can read what it recorded.
    let simulation = Executor(mode: .dryRun)
    /// Changes on every stop. A command checks it on the executor queue right
    /// before it runs, and `halt` changes it before it waits on that queue,
    /// so a command still queued when the user stops never posts input.
    private var generation: UUID {
        get { generationLock.withLock { _generation } }
        set { generationLock.withLock { _generation = newValue } }
    }
    private var _generation = UUID()
    private let generationLock = NSLock()

    func backend(for command: WireCommand) -> Executor? {
        guard !stopped else { return nil }
        if command.mode == InputMode.dryRun.rawValue { return simulation }
        guard command.mode == config.mode.rawValue,
              config.mode != .drive || config.driveConsent else { return nil }
        return executor
    }

    var queue: [WireCommand] = []
    var inFlight: WireCommand?
    /// Input this session started and has not finished: a command queued or
    /// running, or a key or mouse button still held. Stop clears all of it.
    public var inputUnfinished: Bool { inFlight != nil || !queue.isEmpty || !executor.held.isEmpty }
    let work = DispatchQueue(label: "openpa.exec")
    let axWork = DispatchQueue(label: "openpa.ax")
    private var lastSpoken: (text: String, answer: Bool)?
    /// Reads old values before actions and puts them back. Replaceable in tests.
    lazy var undo: UndoDesking = UndoDesk<AXNode>.live(executor: executor, work: work)
    /// The app an AX read looks at, and a target's process by name. Tests
    /// swap them to see which process would have been read.
    var appForAX: (String?, ProcessIdentity?) -> NSRunningApplication? = { AXSearch.app(target: $0, bound: $1) }
    /// The app's windows are black in the picture when the user hides password
    /// managers: then its texts stay here too. Replaceable in tests.
    var isVault: (NSRunningApplication?) -> Bool = { ElementReader.isVault($0) }
    var readTarget: (NSRunningApplication?, Mapping?, Int) -> (entries: [ElementEntry<AXNode>], truncated: Bool) = {
        ElementReader.table(of: $0, mapping: $1, limit: $2)
    }
    /// The elements an `ax.query` answers with: on a shared screen only what
    /// the last picture shows.
    lazy var elementsForAX: (NSRunningApplication?, Mapping?, FrontView?) -> [AXElementInfo] = { [config, isVault] app, mapping, view in
        if config.targetApp != nil {
            return config.capture.hidePasswordManagers && isVault(app) ? [] : AXSearch.elements(of: app, mapping: mapping).1
        }
        guard let mapping else { return [] }
        return ElementReader.frontTable(of: app, mapping: mapping, view: view,
                                        hidesPasswordManagers: config.capture.hidePasswordManagers, limit: 300).entries.map(\.info)
    }
    var processByName: (String) -> pid_t? = { ScreenCapturer.targetProcess($0)?.processIdentifier }
    /// Private mode with no process bound yet (capture not started) or any
    /// more (it stopped): AX answers and state reports read no process at
    /// all, never the first one with the target's name (public #3209).
    var privateUnbound: Bool { config.isPrivate && capturer?.bound == nil }
    public private(set) var live: LiveState?
    /// Whether the app's microphone is capturing right now (push to talk
    /// held, or Live on). The app owns the microphone, so it answers; nil
    /// counts Live alone. Read on the main thread, where brain events land.
    public var microphoneOpen: (() -> Bool)?
    /// Live voice playback; nil, and never made, while `OpenPA.liveVoiceOutput` is off.
    lazy var voice: VoicePlayer? = OpenPA.liveVoiceOutput ? VoicePlayer() : nil
    var lastState: ClientState?
    var lastFocus: (role: String, title: String, context: String)?
    var lastFocusAfter: String?  // the last command run when `lastFocus` was read
    var lastFocusBundle: String?  // the bundle id of the app `lastFocus` was read in
    var lastRanCmd: String?  // cmd_id of the last command this client finished
    var lastFinishedAt: Double?  // session clock, when `lastRanCmd` finished
    /// The container (sheet, dialog, menu, popover, window) of each focus
    /// read, so Return and Space are refused when focus moved into a new one
    /// after the gate read it (`FocusGuard`). The reader is replaced in tests.
    var focusGuard = FocusGuard<AXContainer>()
    var readFocusContainer: (NSRunningApplication?) -> AXContainer? = { AXSearch.focusContainer(of: $0) }
    /// The focused pop-up button's container while keys go to its open menu
    /// (`FocusGuard.allows(opener:)`). Replaceable in tests.
    var readFocusOpener: (NSRunningApplication?) -> AXContainer? = { AXSearch.focusOpener(of: $0) }
    /// The open menu an item sits in, as a focus read's container would name
    /// it. Replaceable in tests.
    var menuOfItem: (AXNode) -> AXContainer? = { item in
        item.parent.flatMap { $0.role == "AXMenu" ? AXContainer($0.element) : nil }
    }
    /// A menu item's name now, as the stale check compares it. Replaceable in tests.
    var titleOfItem: (AXNode) -> String = { AXSearch.menuItemTitle($0) }
    /// The open menu read with each focus read (`AXSearch.menuSnapshot`).
    /// Replaceable in tests.
    var readMenuSnapshot: (NSRunningApplication?) -> MenuSnapshot? = { AXSearch.menuSnapshot(of: $0) }
    /// Recent open-menu reads, newest last, at most `menuSnapshotsKept`.
    var menuSnapshots: [(t: Double, snapshot: MenuSnapshot)] = []
    static let menuSnapshotsKept = 16
    /// The menu items each published element table listed, by the frame it
    /// was for: rects in that frame's pixels. At most `frameMenuItemsKept` frames.
    var frameMenuItems: [UInt32: [(rect: CGRect, title: String)]] = [:]
    static let frameMenuItemsKept = 8

    func recordMenu(_ m: MenuSnapshot, at t: Double) {
        menuSnapshots.append((t, m))
        if menuSnapshots.count > Self.menuSnapshotsKept { menuSnapshots.removeFirst(menuSnapshots.count - Self.menuSnapshotsKept) }
    }

    func recordFrameMenuItems(seq: UInt32, entries: [ElementEntry<AXNode>]) {
        let items = entries.filter { $0.info.role == "AXMenuItem" }.map {
            (rect: CGRect(x: $0.info.x, y: $0.info.y, width: $0.info.w, height: $0.info.h),
             title: ($0.info.title ?? "").isEmpty ? ($0.info.label ?? "") : ($0.info.title ?? ""))
        }
        frameMenuItems[seq] = items
        while frameMenuItems.count > Self.frameMenuItemsKept, let oldest = frameMenuItems.keys.min() { frameMenuItems[oldest] = nil }
    }

    /// The open-menu stale exemption's item check: the item under the point
    /// now has the name the item there had on the line's frame, by every
    /// record of that frame that knows one (the frame's element table, the
    /// last open-menu read at or before it). No record: not proven, so the
    /// click stays stale.
    static func menuItemUnchanged(now: String, atFrame: [String?]) -> Bool {
        let known = atFrame.compactMap { $0 }
        return !known.isEmpty && known.allSatisfy { $0 == now }
    }
    var seenCmds = SeenCommands()  // each cmd_id runs once per session
    var readingFocus = false
    var stateTimer: Timer?
    /// The brain answered session.created and, for the brain the app
    /// started, proved it holds the owner token. Until then nothing leaves
    /// this client but session.create, and nothing the brain sends runs.
    var brainVerified = false
    /// The owner proof the brain must send back (nil: no owner token, any brain).
    var expectedBrainProof: String?
    /// Events, frames, audio and state may go to the brain, and its events
    /// run. With an owner token only once the brain proved it; a brain the
    /// user chose (no token) as before, though capture still waits for
    /// session.created.
    var mayTalk: Bool { brainVerified || config.ownerToken == nil }

    /// Speaks `say` lines; nil = silent. Replaceable (tests use a fake).
    public var speaker: SpeechEngine?

    /// For a drawing at a point: the window under it (the drawing follows it)
    /// and the password fields of the app to check (frames only). Tests
    /// replace it so they never read the real screen.
    public var drawLookup: (_ at: CGPoint, _ pid: pid_t?, _ window: Bool) -> (window: (id: UInt32, origin: CGPoint, pid: pid_t)?, fields: [CGRect]) = { p, pid, window in
        let win = window ? DrawOverlayController.window(at: p) : nil
        let owner = pid ?? win?.pid
        return (win, owner.map { SecureFields.rects(pid: $0) } ?? [])
    }

    /// `poster`: where Drive and Background input goes; nil = this Mac. Tests record it.
    public init(config: SessionConfig, overlay: OverlayController? = nil, poster: EventPoster? = nil) {
        self.config = config
        confirmCountdown = config.confirmCountdown
        speakLive = OpenPA.liveVoiceOutput && config.speakLive
        self.overlay = overlay
        executor = Executor(mode: config.mode, targetApp: config.targetApp, poster: poster, clock: clock)
        executor.restrictClicksToTarget = config.captureMode.restrictsClicks(targetApp: config.targetApp)
        simulation.targetApp = config.targetApp  // element commands check the target even in dry-run
        connection = BrainConnection(url: config.brainURL)
        history = FrameHistory(staleMs: config.staleMs)
        executor.userLeft = { [weak self] in self?.away ?? false }
        let browser: () -> URL? = { [weak self] in
            guard let self, let target = self.config.targetApp else { return nil }
            let bound = self.capturer?.bound
            guard !self.config.isPrivate || bound != nil,
                  let bundle = AXSearch.app(target: target, bound: bound)?.bundleURL?.standardizedFileURL else { return nil }
            // Only an app registered for both web schemes, never an arbitrary URL handler.
            for scheme in ["https", "http"] {
                guard let sample = URL(string: "\(scheme)://example.com"),
                      NSWorkspace.shared.urlsForApplications(toOpen: sample).contains(where: { $0.standardizedFileURL == bundle })
                else { return nil }
            }
            return bundle
        }
        executor.targetBrowser = browser
        // Private Drive types only while the app capture is bound to is in front.
        executor.boundTarget = { [weak self] in
            guard let self, self.config.isPrivate else { return nil }
            return self.capturer?.bound
        }
        simulation.targetBrowser = browser
        if let s = config.speech { setSpeech(s) }
    }

    /// Swap the voice (Settings > Voice changed): stops the old one first.
    public func setSpeech(_ settings: SpeechSettings?) {
        speaker?.stop()
        speaker = settings.flatMap { Speech.make($0) }
    }

    /// Silence now (talk shortcut, Esc). Queued lines are dropped too.
    public func stopSpeaking() { speaker?.stop() }
    public var isSpeaking: Bool { speaker?.isSpeaking ?? false }

    /// One Esc: stop talking and wipe the drawings (the brain hears it).
    /// Esc twice still stops everything.
    func escapePressed() {
        stopSpeaking()
        overlay?.model.clearInk()
        overlay?.drawing.store.clear(byUser: true)
    }

    /// What this client tells the brain it can do.
    var capabilities: [String] {
        var c = OpenPA.capabilities
        if reminders != nil { c.append("reminders") }
        if routines != nil { c.append("routines") }
        if overlay != nil {
            c.append("say.stream")  // the bubble shows a say line's words as they stream
            c.append("draw")
            c.append("speech.heard")  // the app shows what it heard, to fix or confirm
            if config.drawingsVisible && config.captureMode == .screen && !config.isPrivate { c.append("draw.visible") }
        }
        return c
    }

    // MARK: - Lifecycle

    public func start() {
        KeyboardLayout.shared.warmUp()
        connection.onOpen = { [weak self] in self?.opened() }
        connection.onEvent = { [weak self] in self?.handle($0) }
        connection.onMedia = { [weak self] m in
            guard let self, self.mayTalk, m.kind == .voice, OpenPA.liveVoiceOutput, self.speakLive, !self.stopped else { return }
            self.voice?.play(m.payload)
        }
        connection.onClose = { [weak self] why in
            self?.events.disconnected(why)
            self?.close()
        }
        // Drive posts to the HID stream: ask macOS for it, or it is never granted.
        if config.mode == .drive { _ = requestPostAccess() }
        // Connect only after the takeover tap is installed in drive mode.
        if config.inputTap || config.mode == .drive {
            let t = makeTap(clock)
            t.tolerance = config.takeoverTolerance
            t.agentBusy = { [weak self] in self?.acceptsTakeover ?? false }
            t.onDecision = { [weak self] d, _ in
                DispatchQueue.main.async { self?.userInput(d) }
            }
            t.onEscape = { [weak self] in
                DispatchQueue.main.async { self?.escapePressed() }
            }
            if !t.start() {
                if config.mode == .drive {
                    // So Open PA is listed under Input Monitoring to turn on.
                    _ = requestListenAccess()
                    events.disconnected(InputReadiness.driveNeedsInputMonitoring)
                    return
                }
                events.log("input tap unavailable; user takeover detection is off")
            }
            tap = t
        } else {
            events.log("input tap off for this session")
        }
        connection.connect()
        overlay?.model.onStop = { [weak self] in self?.userStop() }
        overlay?.model.onLog = { [weak self] line in self?.events.log(line) }
        overlay?.model.onConfirm = { [weak self] id, ok, source in
            self?.send(EventType.confirmReply, ConfirmReply(confirmID: id, approved: ok, by: source.wire))
        }
        overlay?.drawing.store.onEvent = { [weak self] e in
            guard let self, !self.stopped else { return }
            self.send(EventType.drawEvent, e)
        }
        installCrashRelease()
    }

    public func close() {
        stopped = true
        closed = true
        connection.onEvent = nil
        connection.onOpen = nil
        connection.onClose = nil
        halt(nack: nil)
        (appObservers + screenObservers).forEach { NSWorkspace.shared.notificationCenter.removeObserver($0) }
        appObservers.removeAll()
        screenObservers.removeAll()
        lockObservers.forEach { DistributedNotificationCenter.default().removeObserver($0) }
        lockObservers.removeAll()
        capturing = true  // no more retries
        cancelCaptureRestart()
        capturer?.stop()
        // Electron apps and browsers asked for their accessibility tree go
        // back as they were: here, not on a capture restart inside the session.
        if capturer != nil { SecureFieldMask.restoreManualAccessibility() }
        tap?.stop()
        stateTimer?.invalidate()
        blankTimer?.invalidate()
        connection.close()
    }

    func opened() {
        let displays = Displays.all().map(Displays.info)
        let create = SessionCreate(displays: displays, mode: config.mode, inputBackend: executor.inputBackend, targetApp: config.targetApp,
                                   capture: config.captureMode, confirmations: config.confirmations, capabilities: capabilities)
        var data = (try? JSONValue.from(create)) ?? [:]
        if case .object(var o) = data {
            o["drive_consent"] = .bool(config.driveConsent)
            if let token = config.ownerToken {
                // Prove the token without sending it, and ask the brain to prove it too.
                let nonce = BrainLaunch.newOwnerToken()
                o["owner_nonce"] = .string(nonce)
                o["owner_proof"] = .string(BrainLaunch.ownerProof(token: token, role: .app, nonce: nonce))
                expectedBrainProof = BrainLaunch.ownerProof(token: token, role: .brain, nonce: nonce)
            }
            data = .object(o)
        }
        connection.send(Envelope(type: EventType.sessionCreate, ts: clock.now(), data: data))
        events.log("connected to brain, mode \(public: config.mode.rawValue)")
        // A listener that never answers session.created gets nothing either;
        // the session ends instead of waiting forever.
        DispatchQueue.main.asyncAfter(deadline: .now() + createdTimeout) { [weak self] in
            guard let self, !self.brainVerified, !self.stopped else { return }
            self.events.log("no session.created in time; closing")
            self.events.disconnected(Self.noAnswer)
            self.close()
        }
    }

    /// How long the brain has to answer session.create.
    var createdTimeout: Double = 10
    public static let noAnswer = "The brain did not answer in time, so nothing was sent to it."

    /// session.created arrived. The brain the app started must prove it holds
    /// the owner token first; anything else listening on its port gets no
    /// frame, no state and no input.
    func created(_ c: SessionCreated) -> Bool {
        if let expected = expectedBrainProof {
            guard let proof = c.owner_proof, BrainLaunch.proofsMatch(proof, expected) else {
                events.log("brain did not prove it is the one this app started; closing")
                overlay?.model.showError("Another program answered as the brain")
                events.disconnected(Self.unverifiedBrain)
                close()
                return false
            }
        }
        brainVerified = true
        if startsAway() { setAway(true) }
        if config.captureEnabled {
            startCapture()
        } else if config.blankFrames {
            startBlankFrames()
        }
        stateTimer = Timer.scheduledTimer(withTimeInterval: 0.5, repeats: true) { [weak self] _ in self?.publishState() }
        return true
    }

    public static let unverifiedBrain = "Another program is answering on the brain's port and could not prove it is the brain Open PA started. Nothing was sent to it."

    /// A capturer for this session. A restart (Private mode retry) continues
    /// the numbering: the brain refuses a frame whose seq is not above the
    /// last one it has.
    func newCapturer() -> ScreenCapturer {
        let c = ScreenCapturer(options: configCapture(), clock: clock) { [weak self] f in
            DispatchQueue.main.async {
                self?.noteScreenFrame()
                self?.sendFrame(f)
            }
        }
        c.onComing = { [weak self] n, m, v in DispatchQueue.main.async { self?.frameComing(n, mapping: m, view: v) } }
        c.seq = max(c.seq, lastFrameSeq)
        return c
    }

    func startCapture() {
        guard !away else { return }  // starts when the user is back
        guard !sharingStoppedByUser else { return }  // the user stopped sharing: only a new session shares again
        let c = newCapturer()
        c.onLog = { [weak self] m in DispatchQueue.main.async { self?.events.log(m) } }
        c.onHold = { [weak self] why, since in
            DispatchQueue.main.async { self?.heldFrames(why, since: since) }
        }
        c.onError = { [weak self] e in
            DispatchQueue.main.async {
                self?.events.log("\(e)")
                if e.contains("target app exited") { self?.capturing = false }
                if e == ScreenCapturer.needsAccessibility {
                    self?.overlay?.model.showError("Allow Accessibility to share the screen")
                    self?.events.error(ErrorEvent(code: "accessibility", message: e))
                }
            }
        }
        c.onStop = { [weak self, weak c] error in
            DispatchQueue.main.async {
                guard let self, let c else { return }
                self.captureStopped(c, error: error)
            }
        }
        cancelCaptureRestart()  // this start replaces it (Private mode's own retry)
        capturer = c
        capturing = true
        goneThrough = min(goneThrough, lastFrameSeq)  // its pictures show the displays as they are now
        Task {
            do { try await c.start() } catch {
                await MainActor.run {
                    self.captureStartFailed(c, error: error, permitted: ScreenCapturer.hasPermission)
                }
            }
        }
        watchTargetApp()
        watchScreens()
    }

    /// Replaceable in tests.
    var displaysNow: () -> [DisplayGeometry] = { Displays.all() }
    private var layout: [DisplayGeometry]?
    /// Pictures up to this one show displays that are gone: one was unplugged,
    /// moved or changed its size, so a point on them is now somewhere else.
    private(set) var goneThrough: UInt32 = 0

    /// Looked at with every picture and before every line with a point (freefall 3007).
    func noteLayout() {
        let now = displaysNow()
        guard now != layout else { return }
        let first = layout == nil
        layout = now
        guard !first else { return }
        // The running capture still maps to the old layout: only a new one counts.
        goneThrough = lastFrameSeq
        guard capturing, let c = capturer, restartsCapture(c) else { return }
        goneThrough = .max
        if captureRestart == nil { scheduleCaptureRestart(of: c, after: 1, why: "capture: the displays changed") }
    }

    /// Restarts since the system stopped capture, until a frame gets through;
    /// sets the next one's delay.
    var captureRestarts = 0
    var captureRestart: DispatchWorkItem?
    /// The displays sleep: a capture cannot start until they wake.
    var screensAsleep = false
    var screenObservers: [NSObjectProtocol] = []
    var lockObservers: [NSObjectProtocol] = []

    /// One second after the first stop in a row, doubling up to 30 seconds.
    static func captureRestartDelay(after restarts: Int) -> TimeInterval {
        min(30, pow(2, Double(min(restarts, 5))))
    }

    /// The system stopped a running capture: its display went to sleep, was
    /// unplugged, or was replaced (a closed MacBook puts a stand-in display in
    /// place of a sleeping monitor). Without a restart the brain keeps the
    /// last frame for good and the model acts on a picture of the lock
    /// screen.
    ///
    /// The user stopping the share (the menu bar's screen sharing menu) is not
    /// a system stop: sharing ends for this session, with no restart, and
    /// sleep, lock or unlock do not start it again. Sharing again takes a
    /// reconnect.
    func captureStopped(_ source: ScreenCapturer, error: Error? = nil) {
        if let error, ScreenCapturer.stoppedByUser(error) {
            userStoppedSharing(source)
            return
        }
        guard restartsCapture(source), captureRestart == nil else { return }
        scheduleCaptureRestart(of: source, why: "capture: stopped by the system")
    }

    /// The user stopped this session's sharing. Never cleared: a new session
    /// shares again.
    private(set) var sharingStoppedByUser = false

    func userStoppedSharing(_ source: ScreenCapturer) {
        guard capturer === source, !closed, !sharingStoppedByUser else { return }
        sharingStoppedByUser = true
        cancelCaptureRestart()
        source.stop()
        events.log("capture: stopped by the user; not restarting")
        userStop()  // nothing runs on the last picture
        let message = "Screen capture stopped. Reconnect to share again."
        overlay?.model.showError(message)
        events.error(ErrorEvent(code: "capture_stopped", message: message))
    }

    /// A restart runs while the session is open and `source` is still its
    /// capture. The user's Stop pauses input, not capture: a restart goes
    /// ahead during it, so the user resumes onto the current screen. A
    /// capture that stopped itself (Private mode's shared app exited) stays
    /// stopped, even when a restart was already waiting.
    func restartsCapture(_ source: ScreenCapturer) -> Bool {
        !closed && !away && !sharingStoppedByUser && capturer === source && !source.stopped
    }

    func cancelCaptureRestart() {
        captureRestart?.cancel()
        captureRestart = nil
    }

    /// A frame got through: the last interruption is over, and the next one
    /// starts from the shortest wait and may report its failure again. Not
    /// while a restart waits: that frame is the stopped stream's last one,
    /// and forgetting the stop would make a failed restart give up.
    func captureRecovered() {
        guard captureRestart == nil else { return }
        captureRestarts = 0
        lastCaptureFailure = nil
    }

    /// Start capture again once the display system has settled, on the display
    /// the user is on then. Each try in a row waits longer, unless `delay`
    /// says otherwise; a newer schedule replaces a waiting one.
    func scheduleCaptureRestart(of source: ScreenCapturer, after delay: TimeInterval? = nil, why: LogLine) {
        guard !closed, !sharingStoppedByUser else { return }
        cancelCaptureRestart()
        let wait = delay ?? Self.captureRestartDelay(after: captureRestarts)
        captureRestarts += 1
        events.log("\(why); restarting in \(public: Int(wait)) s")
        let work = DispatchWorkItem { [weak self, weak source] in
            guard let self else { return }
            self.captureRestart = nil
            guard let source, self.connection.isOpen, self.restartsCapture(source) else { return }
            source.stop()
            self.startCapture()
        }
        captureRestart = work
        DispatchQueue.main.asyncAfter(deadline: .now() + wait, execute: work)
    }

    /// A restart while the displays sleep fails (there is nothing to capture),
    /// and the system stops no stream when they wake. So: know when they
    /// sleep, and restart as soon as they wake.
    func watchScreens() {
        guard screenObservers.isEmpty else { return }
        let ws = NSWorkspace.shared.notificationCenter
        screenObservers = [
            ws.addObserver(forName: NSWorkspace.screensDidSleepNotification, object: nil, queue: .main) { [weak self] _ in
                DispatchQueue.main.async { self?.screensAsleep = true }
            },
            ws.addObserver(forName: NSWorkspace.screensDidWakeNotification, object: nil, queue: .main) { [weak self] _ in
                DispatchQueue.main.async { self?.screensWoke() }
            },
        ]
        // Locking the Mac can stop capture without the displays sleeping
        // (#2351). Unlocking counts as a wake, so the picture is fresh within
        // a second instead of after the next wait (up to 30 s).
        let dc = DistributedNotificationCenter.default()
        lockObservers = [
            dc.addObserver(forName: LockWatch.lockedName, object: nil, queue: .main) { [weak self] _ in
                DispatchQueue.main.async { self?.screensAsleep = true }
            },
            dc.addObserver(forName: LockWatch.unlockedName, object: nil, queue: .main) { [weak self] _ in
                DispatchQueue.main.async { self?.screensWoke(why: "capture: the screen was unlocked") }
            },
        ]
    }

    /// The displays woke: a capture the system stopped, waiting or failed,
    /// starts again after a second, not after its next wait.
    func screensWoke(why: LogLine = "capture: the displays woke") {
        screensAsleep = false
        guard !sharingStoppedByUser, captureRestarts > 0, captureRestart != nil || !capturing, let c = capturer else { return }
        scheduleCaptureRestart(of: c, after: 1, why: why)
    }

    private var lastCaptureFailure: String?

    /// The socket can be healthy even when capture never produced a frame.
    /// Keep system error text and private app names out of the overlay.
    func captureStartFailed(_ source: ScreenCapturer, error: Error, permitted: Bool) {
        guard capturer === source, !source.stopped else { return }
        capturing = false
        let cause = error as NSError
        let message: String
        if !permitted {
            message = "Check Screen Recording permission"
        } else if cause.domain == "OpenPA", cause.code == 2 {
            message = source.options.targetApp == nil ? "Choose an app to share" : "Show the shared app's window"
        } else {
            message = "Screen capture failed. Try reconnecting."
        }
        events.log("capture failed: \(public: cause.domain) (\(public: cause.code))")
        if captureRestarts > 0, permitted, !closed, !sharingStoppedByUser {
            // Restarting after a system stop: the display may sleep or not be
            // back yet. Try again instead of reporting what the user cannot
            // fix, and report only after about a minute of tries.
            if screensAsleep {
                events.log("capture: waiting for the displays to wake")
                return
            }
            scheduleCaptureRestart(of: source, why: "capture: restart failed")
            guard captureRestarts > 6 else { return }
        }
        // Launching any app can trigger a retry in Private mode.
        guard lastCaptureFailure != message else { return }
        lastCaptureFailure = message
        overlay?.model.showError(message)
        events.error(ErrorEvent(code: "capture_start", message: message))
    }

    /// False when target-app capture refused (app not on screen yet) or the
    /// bound process exited.
    var capturing = false
    var appObservers: [NSObjectProtocol] = []

    /// Private mode: when the target app launches (or relaunches) after the
    /// session started, or the user switches Space, try capture again. Each
    /// start() binds to the new process instance (pid + start time) from scratch.
    func watchTargetApp() {
        guard config.isPrivate, appObservers.isEmpty else { return }
        let ws = NSWorkspace.shared.notificationCenter
        let retry: (Notification) -> Void = { [weak self] _ in
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) {
                guard let self, self.connection.isOpen, !self.capturing, !self.sharingStoppedByUser else { return }
                self.capturer?.stop()
                self.events.log("capture: retrying target app")
                self.startCapture()
            }
        }
        appObservers = [
            ws.addObserver(forName: NSWorkspace.didLaunchApplicationNotification, object: nil, queue: .main, using: retry),
            ws.addObserver(forName: NSWorkspace.activeSpaceDidChangeNotification, object: nil, queue: .main, using: retry),
        ]
    }

    func configCapture() -> CaptureOptions {
        var o = config.capture
        if o.targetApp == nil { o.targetApp = config.targetApp }
        o.mode = config.captureMode
        // Screen mode: the display the user is working on (the pointer's).
        if o.mode == .screen, let d = Displays.containing(Displays.pointer) { o.displayID = d.id }
        return o
    }

    // MARK: - Outgoing

    func send<T: Encodable>(_ type: String, _ payload: T) {
        guard mayTalk, !away || Self.sentWhileAway.contains(type), let data = try? JSONValue.from(payload) else { return }
        connection.send(Envelope(type: type, session: sessionID, ts: clock.now(), data: data))
    }

    // MARK: - The screen is locked, or another user has the Mac

    /// Nothing is captured, read, asked or done until the user is back; then
    /// the brain waits for Continue. Read on the executor's queue too.
    public private(set) var away: Bool {
        get { generationLock.withLock { _away } }
        set { generationLock.withLock { _away = newValue } }
    }
    private var _away = false
    /// Whether the user is away as the session opens. The app sets it.
    public var startsAway: () -> Bool = { false }
    /// The user's saved routines. Nil: this client keeps none.
    public var routines: [NamedRoutine]? { didSet { if oldValue != routines { sendRoutines() } } }
    private var takesRoutines = false
    private func sendRoutines() {
        if takesRoutines, let routines { send(EventType.routinesSet, RoutinesSet(routines: routines)) }
    }
    /// Nobody asked for this task at this moment: a question gets a no and stops it.
    public var stopsAtQuestion = false
    /// Gives a reminder to macOS or takes it back; the answer is an outcome of
    /// `ReminderAnswer`. Nil: this client has no notifications.
    public var reminders: ((ReminderAsk, @escaping (String) -> Void) -> Void)?

    /// How a step already sent ended, and what stops work or stays on this Mac.
    static let sentWhileAway: Set<String> = [
        EventType.screenLock, EventType.commandResults, EventType.inputNack, EventType.undoPrepared, EventType.undoRestored,
        EventType.reminderAnswer,
        EventType.undoKeep, EventType.receiptGet, EventType.taskDismiss, EventType.taskFinish, EventType.liveStop,
    ]
    /// The brain knows what starts with `held:` ran nothing.
    static let heldAway = "held: the screen is locked"

    public func setAway(_ on: Bool) {
        guard on != away else { return }
        away = on
        events.log("the user is \(public: on ? "away: the screen is locked or another user has the Mac" : "back")")
        send(EventType.screenLock, ScreenLock(on))
        if on {
            cancelCaptureRestart()
            capturer?.stop()
            capturing = false
            speechRun += 1
            voice?.flush()
            speaker?.stop()
            // Said before the commands' answers, so the brain knows why.
            let waiting = queue
            queue.removeAll()
            for cmd in waiting {
                send(EventType.commandResults, CommandResults(results: [
                    commandResult(cmd, ExecOutcome(ok: false, error: Self.heldAway, via: "none")),
                ]))
            }
            busy = inFlight != nil
            // A key held since an earlier step would type on the lock screen.
            work.async { [simulation, executor] in
                simulation.releaseAll()
                executor.releaseAll()
            }
            overlay?.model.withdrawConfirm()
        } else if brainVerified, config.captureEnabled {
            startCapture()
        }
    }

    /// A request still waiting when the lock came is not sent later: say so.
    private func startsLocked() -> Bool {
        if away {
            events.error(ErrorEvent(code: "screen_locked", message: "The screen was locked before this started, so nothing was sent. Ask again."))
        }
        return away
    }

    /// The user's Continue: the task goes on with a fresh picture.
    public func continueTask() {
        guard !away else { return }
        resumeInput()
        send(EventType.taskContinue, [String: String]())
    }

    public func resumeInput() {
        stopped = false
        tap?.resetKillSwitch()
    }

    /// `replay: true` (History's replay) asks the brain to start it as a
    /// model task: the title may be model text, so it is never remembered.
    /// `corrects`: the user fixed what push to talk heard.
    /// `routine`: the Run button. The brain refuses a name it does not have.
    public func sendText(_ text: String, replay: Bool = false, corrects: Bool = false, routine: Bool = false) {
        guard !startsLocked() else { return }
        resumeInput()
        send(EventType.inputTextAppend, InputTextAppend(text: text, replay: replay ? true : nil, routineOnly: routine ? true : nil, corrects: corrects ? true : nil))
    }

    /// Push to talk this app turned into text itself: no audio is sent.
    public func sendHeard(_ heard: Heard, _ release: PushToTalk.Release) {
        guard !startsLocked() else { return }
        resumeInput()
        let p = release.pointer
        send(EventType.inputTextAppend,
             InputTextAppend(text: heard.text, spoken: true, confidence: heard.confidence.map { min(1, max(0, $0)) },
                             clipped: release.clipped ? true : nil,
                             alternatives: Array(heard.alternatives.prefix(4)),
                             pointer: .init(x: Double(p.x).rounded(), y: Double(p.y).rounded())))
    }

    /// The user is talking: the brain may get the model ready. An audio frame with nothing in it.
    public func talkStarted() {
        guard mayTalk, !away else { return }
        connection.send(media: MediaFrame(kind: .pcm16, ts: clock.now(), seq: 0, payload: Data()))
    }

    public func sendAudio(_ chunk: Data, seq: UInt32) {
        guard mayTalk, !away else { return }
        talk.keep(chunk)
        connection.send(media: MediaFrame(kind: .pcm16, ts: clock.now(), seq: seq, payload: chunk))
    }

    /// This push to talk's audio, kept on this Mac only for the on-device
    /// fallback; replaced by the next push to talk. The microphone's thread
    /// appends while the main thread starts, ends and takes it: one lock.
    final class TalkAudio: @unchecked Sendable {
        private let lock = NSLock()
        private var pcm = Data()
        private var keeping = false

        func begin(keeping on: Bool) { lock.withLock { pcm = Data(); keeping = on } }
        func end() { lock.withLock { keeping = false } }
        func keep(_ chunk: Data) {
            lock.withLock {
                if keeping, pcm.count + chunk.count <= SpeechFallback.maxBytes { pcm.append(chunk) }
            }
        }
        /// The recording, emptied: used once. Nothing while one is being
        /// spoken: an answer that comes now is about an earlier one.
        func take() -> Data { lock.withLock { if keeping { return Data() }; defer { pcm = Data() }; return pcm } }
        /// The brain refused the last recording, so a later failure is not about it.
        func refused() { lock.withLock { if !keeping { pcm = Data() } } }
        var copy: Data { lock.withLock { pcm } }
    }

    let talk = TalkAudio()
    /// The kept recording (tests).
    var talkPCM: Data { talk.copy }
    var saidOnDeviceNotice = false
    /// The task whose opened browser its links go to (Executor.openedApp).
    private var openedForTask: String?
    /// Counts stops: text from a recording made before the last one is dropped.
    private(set) var speechRun = 0

    /// The brain could not transcribe this recording (`speech_fallback`):
    /// Apple's on-device speech tries the copy kept on this Mac. The text goes
    /// to the brain like a typed request; when nothing on this Mac can
    /// transcribe it, the brain's message (which says what to set up) shows.
    func transcribeOnDevice(_ pcm: Data, after e: ErrorEvent) async {
        let run = speechRun
        let recognizer = config.onDeviceSpeech
        let locale = config.speechLocale
        let choice = await SpeechFallback.choose(brainAsked: e.speech_fallback == true, recognizer: recognizer,
                                                 locale: locale, hasAudio: !pcm.isEmpty)
        var text: String?
        if choice == .appleOnDevice, let recognizer {
            text = try? await recognizer.transcribe(pcm, locale: locale)
        }
        let heard = text?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        await MainActor.run {
            // Stopped while Apple's speech was still listening (freefall 1812).
            guard self.speechRun == run else { return }
            self.finishOnDevice(heard, after: e)
        }
    }

    func finishOnDevice(_ text: String, after e: ErrorEvent) {
        guard !text.isEmpty else {
            overlay?.model.showError(CompanionNotice.error(code: e.code, message: e.message).short)
            events.error(e)
            return
        }
        // The answer to the open question, not a new task.
        if overlay?.model.hearConfirm(text) == true { return }
        events.log("push to talk: transcribed with Apple's on-device speech (\(e.message))")
        if saidOnDeviceNotice || config.onDeviceIsChosen {
            overlay?.model.transcript(text)
        } else {
            saidOnDeviceNotice = true
            overlay?.model.say(SpeechFallback.notice)
        }
        resumeInput()
        send(EventType.inputTextAppend, InputTextAppend(text: text, spoken: true))
    }

    /// Push to talk pressed (not Live, which streams continuously).
    public func beginTalk() {
        talk.begin(keeping: config.onDeviceSpeech != nil)
    }

    /// Push to talk released. Carries the pointer at that moment, so a spoken
    /// "click" (an instant command) lands where the user points. Typed text
    /// carries none: the pointer is then on the popover, not on the app.
    /// `release`: when and how the keys came up, if that was before now.
    public func endAudio(_ release: PushToTalk.Release? = nil) {
        talk.end()
        let p = release?.pointer ?? Displays.pointer
        let pointer = ClientState.Point(x: Double(p.x).rounded(), y: Double(p.y).rounded())
        send(EventType.inputAudioEnd, AudioEnd(pointer: pointer, clipped: release?.clipped == true ? true : nil))
    }

    struct AudioEnd: Codable {
        var pointer: ClientState.Point
        var clipped: Bool?
    }

    public func taskAction(_ type: String, id: String) { send(type, ["task_id": id]) }

    /// Planner context from the local memory ("" clears it on the brain).
    public func setMemory(_ text: String) {
        send(EventType.memorySet, ["text": text.prefixScalars(WireLimits.memoryChars)])  // the brain refuses longer
    }

    /// Ask the brain to type `text` into the focused field. It runs as a
    /// `type` command through the safety gate in the session's mode, and
    /// comes back down as a normal command. False when there is nothing to type.
    @discardableResult
    public func insertAnswer(_ text: String) -> Bool {
        guard let t = AnswerText.forInsert(text) else { return false }
        resumeInput()
        insertPending = true
        send(EventType.answerInsert, ["text": t])
        return true
    }

    /// Set while an Insert waits for its `type` line (the brain refuses an
    /// Insert while anything else runs, so the next `type` is the Insert's).
    var insertPending = false

    /// Tests replace this; the app asks macOS which app is frontmost.
    var targetFrontmostCheck: (() -> Bool)?

    func targetFrontmost() -> Bool {
        if let check = targetFrontmostCheck { return check() }
        guard let t = config.targetApp, let pid = Apps.find(t)?.processIdentifier else { return false }
        return Apps.frontmost?.processIdentifier == pid
    }

    /// Private mode: Insert types only into the shared app. Background mode
    /// already types into that app's process alone; Drive types into the
    /// frontmost app, so there the shared app must be frontmost. Nil = allowed.
    static func insertRefusal(mode: InputMode, targetApp: String?, targetFrontmost: Bool) -> String? {
        guard let app = targetApp, !app.isEmpty, mode == .drive, !targetFrontmost else { return nil }
        return "off_target_app: Private mode inserts only into \(app); switch to it and try again"
    }

    /// Start the always-on live session (voice + screen). Audio then goes to
    /// the live model continuously via `sendAudio`; no `endAudio` needed.
    /// The user ended Live: words heard before that may still arrive.
    private var liveEnded = false

    public func startLive(provider: String? = nil) {
        liveEnded = false
        stopped = false
        tap?.resetKillSwitch()
        send(EventType.liveStart, LiveStart(provider: provider, speak: speakLive))
    }

    public func stopLive() {
        send(EventType.liveStop, [String: String]())
        voice?.flush()
        liveEnded = true
        if overlay?.model.bubble?.style == .transcript { overlay?.model.bubble = nil }
    }

    static func axTarget(session: String?, query: String?) -> String? { session }

    func answerAX(_ q: AXQuery) {
        guard !away else { return }  // the brain does not wait long for it
        // A session with a target app answers about that target only (in
        // Private mode, the process the capture is bound to); the query's own
        // `app` is ignored.
        let target = Self.axTarget(session: config.targetApp, query: q.app)
        let bound = config.isPrivate ? capturer?.bound : nil
        let mapping = latest
        if privateUnbound {
            // Answered empty now, so the brain is not left waiting for it.
            send(EventType.axResult, AXResult(queryID: q.query_id, app: nil, elements: [], windows: [],
                                              frame: mapping.map { [$0.shotW, $0.shotH] }))
            events.axQuery(q, 0, 0)
            return
        }
        let t0 = Date()
        let read = appForAX, list = elementsForAX, view = latestView
        axWork.async { [weak self] in
            let app = read(target, bound)
            // windows_only: the replan check wants window rects now, not the element walk.
            let (name, els) = q.windows_only == true ? (app?.localizedName, []) : (app?.localizedName, list(app, mapping, view))
            let wins = AXSearch.windowRects(of: app, mapping: mapping)
            let covers = AXSearch.coverRects(of: app, mapping: mapping)
            DispatchQueue.main.async {
                guard let self else { return }
                self.send(EventType.axResult, AXResult(queryID: q.query_id, app: name, elements: els, windows: wins,
                                                          frame: mapping.map { [$0.shotW, $0.shotH] }, covers: covers))
                self.events.axQuery(q, els.count, Date().timeIntervalSince(t0) * 1000)
            }
        }
    }

    var blankTimer: Timer?

    /// Gray frames shaped like the main display (no pixels from the screen).
    /// With no active display (screen locked and asleep, or a headless
    /// machine) they take a fixed 1440 x 900 point shape instead.
    func startBlankFrames() {
        let display = Displays.all().first
            ?? DisplayGeometry(id: CGMainDisplayID(), x: 0, y: 0, widthPt: 1440, heightPt: 900, scale: 2)
        let map = Displays.mapping(for: display)
        guard let jpeg = Self.grayJPEG(width: map.shotW, height: map.shotH) else { return }
        var seq: UInt32 = 0
        let tick = { [weak self] in
            guard let self, !self.stopped else { return }
            seq &+= 1
            self.sendFrame(CapturedFrame(jpeg: jpeg, seq: seq, ts: self.clock.now(), width: map.shotW, height: map.shotH,
                                         display: display))
        }
        tick()
        blankTimer = Timer.scheduledTimer(withTimeInterval: 0.5, repeats: true) { _ in tick() }
    }

    static func grayJPEG(width: Int, height: Int) -> Data? {
        guard width > 0, height > 0,
              let ctx = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: 0,
                                  space: CGColorSpaceCreateDeviceRGB(),
                                  bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else { return nil }
        ctx.setFillColor(CGColor(gray: 0.85, alpha: 1))
        ctx.fill(CGRect(x: 0, y: 0, width: width, height: height))
        guard let img = ctx.makeImage() else { return nil }
        return NSBitmapImageRep(cgImage: img).representation(using: .jpeg, properties: [.compressionFactor: 0.7])
    }

    func sendFrame(_ f: CapturedFrame) {
        guard connection.isOpen, mayTalk, !away else { return }
        captureRecovered()
        noteLayout()
        lastFrameSeq = max(lastFrameSeq, f.seq)
        // A frame goes out: whatever held frames before (even a capture that
        // was restarted while holding) is over.
        if framesHeld != nil { heldFrames(nil, since: 0) }
        connection.send(media: MediaFrame(kind: .jpeg, ts: f.ts, seq: f.seq, payload: f.jpeg))
        // During a task, something on screen must say so (review-1 reads these lines).
        if IndicatorWatch.check(.frame) { events.log("indicator miss: frame \(public: f.seq), \(public: IndicatorWatch.counts)") }
        send(EventType.mediaFrameMeta, f.meta)
        history.record(seq: f.seq, ts: f.ts, changedRect: f.changedRect, changedRects: f.changedRects)
        frames[f.seq] = f.mapping
        if frames.count > 64, let oldest = frames.keys.min() { frames[oldest] = nil }
        latest = f.mapping
        lastShot = (f.seq, f.jpeg)
        events.frame(f)
        latestView = f.view
        refreshElements(seq: f.seq, mapping: f.mapping, coming: f.coming, view: f.view)
    }

    /// The newest picture as it was sent: what is hidden in it stays hidden here.
    private var lastShot: (seq: UInt32, jpeg: Data)?
    private let textWork = DispatchQueue(label: "openpa.screen-text", qos: .userInitiated)

    func readText(_ r: ScreenTextGet) {
        guard !stopped, !away, mayTalk, !privateUnbound, let shot = lastShot, shot.seq == r.frame_seq else {
            return send(EventType.screenText, ScreenText(id: r.id, lines: []))
        }
        textWork.async { [weak self] in
            let lines = ScreenTextReader.read(jpeg: shot.jpeg)
            DispatchQueue.main.async { self?.send(EventType.screenText, ScreenText(id: r.id, lines: lines)) }
        }
    }

    // MARK: element tables (ax.elements)

    var tables = ElementTableStore<AXNode>()
    var lastTable: (id: String, entries: [ElementEntry<AXNode>], size: [Int], truncated: Bool)?
    /// The process each table in `tables` was read from.
    var tableOwners: [String: ProcessIdentity] = [:]
    public private(set) var elementReads: [Double] = []  // ms per table read, for logs and benches

    struct TableRead {
        var entries: [ElementEntry<AXNode>] = []
        var truncated = false
        var owner: ProcessIdentity?
        var ms = 0.0
    }
    /// One read of the target app, or without one of the app in front. Runs on
    /// `axWork`. Replaceable in tests.
    lazy var readTable: (Mapping, ProcessIdentity?, FrontView?) -> TableRead = { [config, appForAX, isVault, readTarget] mapping, bound, view in
        let t0 = Date()
        let app = appForAX(config.targetApp, bound)
        if config.targetApp != nil, config.capture.hidePasswordManagers, isVault(app) { return TableRead() }
        let read = config.targetApp != nil ? readTarget(app, mapping, ElementOrdering.defaultLimit)
            : ElementReader.frontTable(of: app, mapping: mapping, view: view, hidesPasswordManagers: config.capture.hidePasswordManagers)
        return TableRead(entries: read.entries, truncated: read.truncated,
                         owner: app.flatMap { ProcessIdentity.of($0.processIdentifier) }, ms: Date().timeIntervalSince(t0) * 1000)
    }
    /// The read under way, or done and waiting for its frame. `coming` is the
    /// capture it began with (`ScreenCapturer.onComing`), `seq` its frame once
    /// that is out.
    private var reading: (coming: Int?, mapping: Mapping, seq: UInt32?, done: TableRead?)?
    private var pendingElements: (seq: UInt32, mapping: Mapping, view: FrontView?)?
    /// The screen as the newest frame was taken.
    private var latestView: FrontView?

    /// The process the capture is bound to, and whether a table may be read
    /// at all: in Private mode never before there is one.
    private var readsElements: Bool { !stopped && !away && mayTalk && (config.targetApp != nil ? !privateUnbound : !config.isPrivate) }

    /// A frame is being encoded: read the elements meanwhile, so the picture
    /// and the button list reach the brain together. The read starts after the
    /// frame's pixels were captured, as one started after sending it would.
    func frameComing(_ coming: Int, mapping: Mapping, view: FrontView? = nil) {
        guard readsElements, connection.isOpen, pendingElements == nil else { return }
        if let r = reading, r.done == nil { return }  // one read at a time
        startRead(coming: coming, mapping: mapping, seq: nil, view: view)
    }

    /// With each frame, send the element table read for it when it changed
    /// (else a short `unchanged` note, so the brain knows the table it has
    /// still holds for this frame). With a target app the table holds that
    /// app's elements and nothing else (in Private mode, of the process
    /// instance the capture is bound to); on a shared screen, those of the app
    /// in front that the picture shows. One read at a time; the newest frame
    /// waiting goes next.
    func refreshElements(seq: UInt32, mapping: Mapping, coming: Int? = nil, view: FrontView? = nil) {
        guard readsElements else { return }
        if var r = reading {
            // Only the read that began with this very frame counts for it: an
            // earlier one may have seen the screen as it was before.
            if let coming, r.coming == coming, r.seq == nil, r.mapping == mapping {
                r.seq = seq
                reading = r
                if let done = r.done { finishRead(done) }
                return
            }
            if r.done == nil {
                pendingElements = (seq, mapping, view)
                return
            }
        }
        startRead(coming: nil, mapping: mapping, seq: seq, view: view)
    }

    private func startRead(coming: Int?, mapping: Mapping, seq: UInt32?, view: FrontView?) {
        reading = (coming, mapping, seq, nil)
        let read = readTable, bound = capturer?.bound
        axWork.async { [weak self] in
            let done = read(mapping, bound, view)
            DispatchQueue.main.async { self?.finishRead(done) }
        }
    }

    private func finishRead(_ done: TableRead) {
        guard var r = reading else { return }
        if r.done == nil {
            elementReads.append(done.ms)
            if elementReads.count > 200 { elementReads.removeFirst(100) }
        }
        if let seq = r.seq {
            reading = nil
            publishTable(seq: seq, mapping: r.mapping, entries: done.entries, truncated: done.truncated, owner: done.owner)
        } else if pendingElements == nil {
            r.done = done  // its frame is still being encoded, or was held back
            reading = r
            return
        } else {
            reading = nil  // its frame never came; a later one waits
        }
        if let next = pendingElements {
            pendingElements = nil
            refreshElements(seq: next.seq, mapping: next.mapping, view: next.view)
        }
    }

    /// The brain already has this list, complete or shortened the same way.
    func sameTable(_ entries: [ElementEntry<AXNode>], truncated: Bool, size: [Int]) -> Bool {
        guard let last = lastTable else { return false }
        return last.size == size && last.truncated == truncated && ElementOrdering.sameTable(last.entries, entries)
    }

    func publishTable(seq: UInt32, mapping: Mapping, entries: [ElementEntry<AXNode>], truncated: Bool, owner: ProcessIdentity? = nil) {
        guard connection.isOpen else { return }
        // This read's own menu items, for the open-menu stale check, also
        // when the table goes out as unchanged.
        recordFrameMenuItems(seq: seq, entries: entries)
        let size = [mapping.shotW, mapping.shotH]
        if let last = lastTable, tableOwners[last.id] == owner, sameTable(entries, truncated: truncated, size: size) {
            send(EventType.axElements, AXElements(table: last.id, frameSeq: seq, frame: size, elements: nil, unchanged: true))
            return
        }
        let id = tables.add(entries)
        tableOwners[id] = owner
        tableOwners = tableOwners.filter { tables.order.contains($0.key) }
        lastTable = (id, entries, size, truncated)
        send(EventType.axElements, AXElements(table: id, frameSeq: seq, frame: size, elements: entries.map(\.info),
                                              truncated: truncated ? true : nil))
    }

    /// The label the overlay shows for the brain's `label`. "Listening" is
    /// the brain's resting label: it sends it between tasks whether or not
    /// anything is heard. It shows only while this client's microphone is
    /// capturing, and as idle otherwise (public #1242). A client that
    /// streams no microphone never shows it (public #1182).
    static func shownLabel(_ label: String, microphoneOpen: Bool) -> String {
        !microphoneOpen && label == AgentLabel.listening.rawValue ? AgentLabel.idle.rawValue : label
    }

    /// This client's microphone is capturing now: the app's answer
    /// (`microphoneOpen`) when it gives one, else whether Live is on.
    var microphoneCapturing: Bool {
        config.sendsMicrophone && (microphoneOpen?() ?? (live != nil))
    }

    /// The frontmost app name the brain may see (it goes into the planner's
    /// context): in Private mode only the target's own name, never another
    /// app's; on the whole screen, whichever app is in front.
    static func reportedFrontmost(name: String?, pid: pid_t?, hasTarget: Bool, targetPID: pid_t?) -> String? {
        guard hasTarget else { return name }
        guard let pid, let targetPID, pid == targetPID else { return nil }
        return name
    }

    /// The front app's bundle id for client.state, only while a key line
    /// would go to that same app (`keysPID`: `Executor.targetPID(at: nil)`).
    /// In Background mode keys go to the app last acted on, which need not be
    /// in front: a Return for a chat window behind must not borrow the
    /// exemption of the editor in front. Unknown or over 255 characters: nil.
    static func reportedBundle(_ bundle: String?, frontPID: pid_t?, keysPID: pid_t?) -> String? {
        guard let bundle, bundle.count <= 255, let frontPID, let keysPID, frontPID == keysPID else { return nil }
        return bundle
    }

    /// The bundle id of the app key lines go to (`keys_bundle`), for the
    /// brain to check that a focus report was read in that app. Over 255
    /// characters or unknown: nil, and the report counts as unknown focus.
    static func keysBundle(_ bundle: String?) -> String? {
        guard let bundle, !bundle.isEmpty, bundle.count <= 255 else { return nil }
        return bundle
    }

    /// Frames held for a while (SecureFieldMask): the brain pauses until they
    /// flow again, and the user sees why.
    var framesHeld: (why: SecureFieldMask.Hold, since: Double)?
    /// The last frame seq sent this session, across capture restarts.
    var lastFrameSeq: UInt32 = 0

    /// When ScreenCaptureKit last delivered a real frame (never the gray
    /// self-test frames). Proof that Screen Recording works even when
    /// `CGPreflightScreenCaptureAccess()` says it does not.
    public private(set) var lastScreenFrameAt: Date?

    /// Called on the main queue for every captured screen frame.
    public func noteScreenFrame(at date: Date = Date()) {
        lastScreenFrameAt = date
    }

    func heldFrames(_ why: SecureFieldMask.Hold?, since: Double) {
        framesHeld = why.map { ($0, since) }
        if let why {
            events.log("frames held for \(public: Int(clock.now() - since)) s: \(public: why.rawValue)")
            overlay?.model.showError(why.overlayText)
        } else {
            events.log("frames flow again")
        }
        lastState = nil  // report the change now
        publishState(force: true)
    }

    /// A client.state now, even if nothing changed, with focus read again in
    /// the app now in front: the app gave the keyboard back to that app
    /// before an ask, and the brain plans the ask's first line on this report.
    /// `then` runs on the main thread once it went out (the ask follows it).
    public func reportStateNow(then: @escaping () -> Void = {}) {
        guard mayTalk else { then(); return }
        if privateUnbound {
            lastFocus = nil  // no process to read focus from
            lastState = nil
            publishState(force: true)
            then()
            return
        }
        let trusted = AXPermission.trusted
        let app = appForAX(config.targetApp, capturer?.bound)
        let after = lastRanCmd
        let bundle = app?.bundleIdentifier
        let readContainer = readFocusContainer
        DispatchQueue.global(qos: .utility).async { [weak self] in
            let f = trusted ? AXSearch.focus(of: app) : nil
            let container = trusted ? readContainer(app) : nil
            DispatchQueue.main.async {
                guard let self else { then(); return }
                if trusted {
                    self.lastFocus = f
                    self.lastFocusAfter = after
                    self.lastFocusBundle = bundle
                    self.focusGuard.record(container, at: self.clock.now())
                }
                self.lastState = nil
                self.publishState(force: true)
                then()
            }
        }
    }

    func publishState(force: Bool = false) {
        guard mayTalk, !away else { return }
        let front = Apps.frontmost
        let p = Displays.pointer
        guard !busy || force else { return }
        let unbound = privateUnbound
        let byName = processByName
        let targetPID = unbound ? nil : config.targetApp.flatMap { t in capturer?.bound?.pid ?? byName(t) }
        let frontName = Self.reportedFrontmost(name: front?.localizedName, pid: front?.processIdentifier,
                                               hasTarget: config.isPrivate, targetPID: targetPID)
        // What Space or Return would press, for the brain's safety gate: read
        // only from the app AX may read (the target, else the frontmost app),
        // off the main thread so an app that hangs cannot stall the client;
        // the next report carries it.
        // Each read carries the last command that had run when it started
        // (`after_cmd`): the brain discards a read that a later focus-moving
        // command may have made stale, however late the read arrives. It also
        // names the app it was read in (`bundle`): the report that first names
        // a new front app still carries this read of the app before.
        if unbound {
            lastFocus = nil  // the focus of a process no longer (or not yet) shared
        } else if AXPermission.trusted, !readingFocus {
            readingFocus = true
            let app = appForAX(config.targetApp, capturer?.bound)
            let after = lastRanCmd
            let bundle = app?.bundleIdentifier
            let readContainer = readFocusContainer
            let readMenu = readMenuSnapshot
            let listed = isVault
            DispatchQueue.global(qos: .utility).async { [weak self] in
                // Nothing of an app on the list, not even what has the focus.
                let app = listed(app) ? nil : app
                let f = AXSearch.focus(of: app)
                let container = readContainer(app)
                let menu = readMenu(app)
                DispatchQueue.main.async {
                    guard let self else { return }
                    self.lastFocus = f
                    self.lastFocusAfter = after
                    self.lastFocusBundle = bundle
                    let t = self.clock.now()
                    self.focusGuard.record(container, at: t)
                    if let menu { self.recordMenu(menu, at: t) }
                    self.readingFocus = false
                }
            }
        }
        let focus = lastFocus
        var s = ClientState(held: executor.held.names, frontmostApp: frontName, pointerX: p.x.rounded(), pointerY: p.y.rounded(),
                            axFocus: focus.map { ($0.role, $0.title) }, focusContext: focus?.context,
                            focusAfterCmd: lastFocusAfter, focusBundle: lastFocusBundle)
        s.front_after_cmd = lastRanCmd  // `front` was read above, on this same turn of the main thread
        // Its bundle id under the same rule, and only while keys go to it:
        // the safety gate lets Return in a text area run only in a short list
        // of editor apps it names.
        let keysPID = executor.targetPID(at: nil, waitForLaunch: false)
        s.frontmost_bundle = Self.reportedBundle(
            Self.reportedFrontmost(name: front?.bundleIdentifier, pid: front?.processIdentifier,
                                   hasTarget: config.isPrivate, targetPID: targetPID),
            frontPID: front?.processIdentifier, keysPID: keysPID)
        s.keys_bundle = Self.keysBundle(keysPID.flatMap { NSRunningApplication(processIdentifier: $0)?.bundleIdentifier })
        s.frames_held = framesHeld?.why.rawValue
        s.frames_held_since = framesHeld?.since
        // Only on change, and the pointer only coarsely, to keep traffic low.
        var coarse = s
        coarse.pointer = .init(x: (p.x / 50).rounded() * 50, y: (p.y / 50).rounded() * 50)
        guard coarse != lastState else { return }
        lastState = coarse
        var data = (try? JSONValue.from(s)) ?? [:]
        if case .object(var o) = data {
            o["drive_consent"] = .bool(config.driveConsent)
            data = .object(o)
        }
        connection.send(Envelope(type: EventType.clientState, session: sessionID, ts: clock.now(), data: data))
    }

    // MARK: - Incoming

    func handle(_ env: Envelope) {
        // Before the brain is verified only session.created counts: no
        // command, AX query or confirmation from it runs.
        guard mayTalk || env.type == EventType.sessionCreated else { return }
        switch env.type {
        case EventType.sessionCreated:
            guard !brainVerified else { return }  // one per session
            if let c = try? env.payload(SessionCreated.self), created(c) {
                sessionID = c.session
                seenCmds.reset()  // a new session numbers its commands from 1 again
                takesRoutines = c.routines == true
                if routines?.isEmpty == false { sendRoutines() }  // before any queued request
                events.connected(c)
            }
        case EventType.labelUpdated:
            if let l = try? env.payload(LabelUpdated.self) {
                // The first response can take seconds. A confirmation
                // is waiting for the user to click or type.
                planning = l.label == "Thinking" || l.label == "Working"
                if l.label == "Paused" { speechRun += 1 }
                if l.label == "Paused" || l.label == "Listening" {
                    takeoverPending = false
                    halt(nack: nil)
                }
                // The brain's "Paused" answering the user's stop keeps "Stopped" on screen.
                if !(stopped && l.label == "Paused") {
                    overlay?.model.setLabel(Self.shownLabel(l.label, microphoneOpen: microphoneCapturing), detail: l.detail)
                }
                events.label(l)
            }
        case EventType.commands:
            guard !takeoverPending else { return }  // old commands may still be in flight
            if let c = try? env.payload(CommandsEvent.self) {
                // A command delivered again never runs twice; the brain
                // already has (or will get) the first run's result.
                let fresh = c.cmds.filter { cmd in
                    if seenCmds.take(cmd.cmd_id) { return true }
                    events.log("cmd \(id: cmd.cmd_id): delivered again, not run")
                    return false
                }
                queue += fresh.map { var w = $0; if w.frame_seq == nil { w.frame_seq = c.frame_seq }; return w }
                pump()
            }
        case EventType.safetyStarted, EventType.safetyFinished:
            if let s = try? env.payload(SafetyEvent.self) {
                if env.type == EventType.safetyStarted { preview(s) }
                events.safety(s, env.type == EventType.safetyFinished)
                // Blocked, or allowed and then not sent after all (stale target,
                // repeat guard): no click comes, so the pointer goes back now.
                if s.outcome == "block" || s.withdrawn == true { overlay?.model.cancelPreview() }
                if s.outcome == "block" { overlay?.model.showError(s.reason ?? "Blocked for safety") }  // showError fits it in 40
            }
        case EventType.confirmRequest:
            guard !takeoverPending, !away else { return }
            if let r = try? env.payload(ConfirmRequest.self) { confirm(r) }
        case EventType.undoPrepare:
            prepareUndo(env)
        case EventType.undoRestore:
            restoreUndo(env)
        case EventType.screenTextGet:
            if let r = strict(ScreenTextGet.self, env) { readText(r) }
        case EventType.reminderAsk:
            remind(env)
        case EventType.undoReport:
            if let r = strict(UndoReport.self, env) { events.undoReport(r) }
        case EventType.undoRecover:
            if let r = strict(UndoRecover.self, env) { events.undoRecover(r.tasks) }
        case EventType.taskHold:
            if let h = strict(TaskHold.self, env) { events.taskHold(h.state) }
        case EventType.receiptShow:
            if let r = strict(ReceiptShow.self, env) { events.receipt(r.receipt) }
        case EventType.inkDraw:
            if let i = try? env.payload(InkDraw.self) { ink(i) }
        case EventType.say:
            if let s = try? env.payload(SayEvent.self) { say(Words.said(s.text, s.say)) }
        case EventType.sayPartial:
            // Words of a say line still streaming: shown only, never spoken
            // or logged; the complete `say` does both, as before.
            if let p = try? env.payload(SayPartial.self) {
                if p.withdrawn == true { overlay?.model.withdrawPartialSay() } else { overlay?.model.sayPartial(p.text) }
            }
        case EventType.taskUpdated:
            if let t = try? env.payload(TaskUpdated.self) {
                if t.state == "active", t.task_id != openedForTask {
                    openedForTask = t.task_id
                    lastSpoken = nil
                    work.async { [executor] in executor.openedApp = nil }
                }
                if t.state == "done", !t.needsAnswer, overlay?.model.state != .error { overlay?.model.set(state: .done) }
                events.task(t)
            }
        case EventType.axQuery:
            if let q = try? env.payload(AXQuery.self) { answerAX(q) }
        case EventType.liveState:
            if let l = try? env.payload(LiveState.self) {
                live = l.on ? l : nil
                if !l.on {
                    voice?.flush()
                    if overlay?.model.bubble?.style == .transcript { overlay?.model.bubble = nil }
                }
                overlay?.model.set(state: l.on && config.sendsMicrophone ? .listening : .idle)
                if let e = l.error { overlay?.model.showError(e) }
                events.liveState(l)
            }
        case EventType.liveTranscript:
            if let t = try? env.payload(LiveTranscript.self) {
                if t.role == "user", t.final == true { overlay?.model.hearConfirm(t.text) }
                if t.role == "user" { if !liveEnded { overlay?.model.transcript(t.text) } } else { overlay?.model.say(t.text) }
                events.liveTranscript(t)
            }
        case EventType.speechHeard:
            if let h = try? env.payload(SpeechHeard.self) {
                if h.status == .run { overlay?.model.transcript(h.text) }
                events.heard(h)
            }
        case EventType.liveActivity:
            if let a = try? env.payload(LiveActivity.self) {
                if a.interrupted == true { voice?.flush() }
                // Not while a question is open: leaving Waiting answers it no,
                // and what they are saying may be the answer.
                if a.who == "user", a.active, !busy, overlay?.model.confirm == nil { overlay?.model.set(state: .listening) }
                events.liveActivity(a)
            }
        case EventType.clockReport:
            if let c = try? env.payload(ClockReport.self) { events.clock(c) }
        case EventType.providersNotice:
            if let n = try? env.payload(ProvidersNotice.self) { events.notice(n) }
        case EventType.error:
            if let e = try? env.payload(ErrorEvent.self) {
                if e.code == "audio_busy" { talk.refused() }
                if e.code == "audio", e.speech_fallback == true, config.onDeviceSpeech != nil {
                    let pcm = talk.take()
                    if !pcm.isEmpty {
                        Task { await self.transcribeOnDevice(pcm, after: e) }
                        return
                    }
                }
                if e.code == "insert" || e.code == "bad_event" { insertPending = false }  // that Insert will not come down
                // A plain line that fits; the app puts the whole reason in the answer card.
                overlay?.model.showError(CompanionNotice.error(code: e.code, message: e.message).short)
                events.error(e)
            }
        default:
            events.log("unhandled event \(env.type)")
        }
    }

    // MARK: - Undo

    /// A message that does not fit the contract is dropped whole, and logged without its text.
    private func strict<T: Decodable>(_ type: T.Type, _ env: Envelope) -> T? {
        do { return try env.payload(type) } catch {
            events.log("bad \(public: env.type), ignored")
            return nil
        }
    }

    /// Where a line will act on screen, in global points.
    private func globalPoint(_ command: Command, _ cmd: WireCommand) -> CGPoint? {
        guard let p = command.point, let m = cmd.frame_seq.flatMap({ frames[$0] }) ?? latest else { return nil }
        let g = m.toGlobal(Double(p.x), Double(p.y))
        return CGPoint(x: g.x, y: g.y)
    }

    private func command(of cmd: WireCommand) -> Command? {
        let m = cmd.frame_seq.flatMap { frames[$0] } ?? latest
        return CommandParser.parse(cmd.line, width: m?.shotW, height: m?.shotH)?.command
    }

    private func element(of cmd: WireCommand, _ command: Command) -> AXNode? {
        guard let ref = cmd.element, ref.n == command.element else { return nil }
        return tables.lookup(table: ref.table, n: ref.n)?.ref
    }

    func prepareUndo(_ env: Envelope) {
        guard let r = strict(UndoPrepare.self, env) else {
            // The brain waits for this answer: say no at once when the id can be read.
            if let id = env.data["id"]?.string, !id.isEmpty, id.count <= 200 {
                send(EventType.undoPrepared, UndoPrepared(id: id, restorable: false, reason: "bad_message"))
            }
            return
        }
        func no(_ why: String) { send(EventType.undoPrepared, UndoPrepared(id: r.id, restorable: false, reason: why)) }
        guard !takeoverPending, !away, let backend = backend(for: r.cmd) else { return no("stopped") }
        guard backend !== simulation, backend.mode != .guide, !privateUnbound else { return no("not_supported") }
        guard let command = command(of: r.cmd) else { return no("not_supported") }
        undo.prepare(id: r.id, command: command, element: element(of: r.cmd, command), point: globalPoint(command, r.cmd)) { [weak self] p in
            self?.send(EventType.undoPrepared, p)
        }
    }

    /// A set needs the user's Mac as it was asked; a cancel is always taken.
    func remind(_ env: Envelope) {
        guard let r = strict(ReminderAsk.self, env) else { return }
        func answer(_ out: String) { send(EventType.reminderAnswer, ReminderAnswer(id: r.id, outcome: out)) }
        guard let reminders, r.do == "cancel" || (r.do == "set" && !stopped && !takeoverPending && !away) else { return answer("failed") }
        reminders(r) { [weak self] out in
            self?.send(EventType.reminderAnswer, ReminderAnswer(id: r.id, outcome: out))
        }
    }

    func restoreUndo(_ env: Envelope) {
        guard let r = strict(UndoRestore.self, env) else {
            if let id = env.data["id"]?.string, !id.isEmpty, id.count <= 200 {
                send(EventType.undoRestored, UndoRestored(id: id, outcome: "failed"))
            }
            return
        }
        guard !stopped, !takeoverPending, !away else {
            send(EventType.undoRestored, UndoRestored(id: r.id, outcome: "failed"))
            return
        }
        // Open PA's own changes are not the user's: nothing here may approve a card.
        InjectedInput.shared.begin()
        undo.restore(r) { [weak self] out in
            InjectedInput.shared.end()
            self?.send(EventType.undoRestored, out)
        }
    }

    /// Undo buttons: the last change, or everything the task did.
    public func requestUndo(task: String?, askOld: Bool = false) {
        resumeInput()
        send(EventType.undoRequest, UndoRequest(scope: task == nil ? "last" : "task", task: task, askOld: askOld))
    }
    /// The undo shortcut: the last task's receipt, and nothing is undone.
    public func previewUndo() { send(EventType.undoPreview, [String: String]()) }
    public func keepTask(_ task: String) { send(EventType.undoKeep, UndoTaskRef(task)) }
    /// The user chose to start a cut-off task again.
    public func startAgain(_ task: String) {
        resumeInput()
        send(EventType.taskAgain, UndoTaskRef(task))
    }
    public func getReceipt(_ task: String) { send(EventType.receiptGet, UndoTaskRef(task)) }
    public func startDemo() {
        resumeInput()
        send(EventType.demoStart, [String: String]())
    }

    /// The command ran (or was refused): finish it, with the new value when it
    /// belongs to a journal row. The read waits on undo's queue, never on Stop's.
    func settle(_ cmd: WireCommand, _ command: Command?, _ out: ExecOutcome, ticket: UUID) {
        guard let id = cmd.journal_id else { return finish(cmd, out) }
        // Refused before anything was posted: a value that differs now is the user's.
        if out.via == "none", out.error == "stale_target" { return finish(cmd, out) }
        undo.after(id: id, command: command, outcome: out, stopped: { [weak self] in self?.generation != ticket }) { [weak self] u in
            guard let self, self.generation == ticket else { return }
            self.finish(cmd, out, undo: u)
        }
    }

    /// Checked on the executor queue, right before the action posts: the value
    /// the brain saved is no longer the one there, so nothing may be changed.
    private func undoMoved(_ cmd: WireCommand, _ command: Command, element: AXNode?, point: CGPoint?) -> ExecOutcome? {
        guard let id = cmd.journal_id, let why = undo.changed(id: id, command: command, element: element, point: point) else { return nil }
        return ExecOutcome(ok: false, error: "stale_target", via: "none", observed: ["detail": "\(why); nothing was changed"])
    }

    /// The gate is deciding a line that acts at a point: fly the pointer there
    /// now, so the user sees where it will act before the decision lands.
    /// Feedback only: nothing is posted until the line itself arrives, and
    /// the preview lands with no click ripple. A block, a declined or timed
    /// out confirmation, a withdrawn line or Stop takes it back
    /// (`BuddyModel.cancelPreview`).
    func preview(_ s: SafetyEvent) {
        guard !takeoverPending, !stopped, config.flyToTargets, let o = overlay,
              let p = Self.previewPoint(s, mapping: s.frame_seq.flatMap { frames[$0] } ?? latest) else { return }
        o.model.preview(to: p)
    }

    /// The global point a `computer.safety.started` target names, or nil.
    static func previewPoint(_ s: SafetyEvent, mapping: Mapping?) -> CGPoint? {
        guard let t = s.target, let m = mapping, t.x.isFinite, t.y.isFinite else { return nil }
        let g = m.toGlobal(t.x, t.y)
        return CGPoint(x: g.x, y: g.y)
    }

    /// The pill waits the shorter of the brain's countdown and Settings.
    /// A missing or nonsense value falls back to the 10 s cap.
    static func confirmWait(requested: Double, limit: Double) -> Double {
        let cap = limit.isFinite && limit > 0 ? limit : 10
        let asked = requested.isFinite && requested > 0 ? requested : cap
        return min(asked, cap)
    }

    func confirm(_ r: ConfirmRequest) {
        if stopsAtQuestion {
            send(EventType.confirmReply, ConfirmReply(confirmID: r.confirm_id, approved: false))
            userStop()
            events.stoppedAtQuestion(r.summary)
            return
        }
        if let o = overlay {
            o.model.requestConfirm(id: r.confirm_id, summary: r.summary,
                                   countdown: Self.confirmWait(requested: r.countdown_s, limit: confirmCountdown),
                                   ask: BuddyModel.ConfirmAsk(r))
        } else {
            let ok = config.autoConfirm ?? false
            events.log("confirmation \(public: ok ? "approved" : "denied") by --confirm policy")
            send(EventType.confirmReply, ConfirmReply(confirmID: r.confirm_id, approved: ok))
        }
    }

    func ink(_ i: InkDraw) {
        guard let o = overlay, let m = latest else { return }
        let x = i.params["x"]?.double ?? 0, y = i.params["y"]?.double ?? 0
        let w = i.params["w"]?.double ?? i.params["r"].map { ($0.double ?? 10) * 2 } ?? 40
        let h = i.params["h"]?.double ?? w
        let a = m.toGlobal(x, y), b = m.toGlobal(x + w, y + h)
        let color = Theme.Palette.canopyFill
        o.model.draw(.init(shape: i.shape, rect: CGRect(x: a.x, y: a.y, width: b.x - a.x, height: b.y - a.y), color: color,
                           until: BuddyModel.now + Double(i.ttl_ms ?? 1200) / 1000, text: i.params["text"]?.string,
                           clip: inkClip(m)))
    }

    /// A `say` line: the bubble, and out loud when Settings > Voice says so.
    /// Never while the user talks, or while Live is on.
    func say(_ text: String) {
        overlay?.model.say(text)
        speak(text, answer: false)
        events.say(text)
    }

    /// The voice, for a `say` line and a written answer. A model may send the
    /// same words as both: they are heard once.
    private func speak(_ text: String, answer: Bool) {
        guard live == nil, !stopped, microphoneOpen?() != true, let speaker, let said = SpokenText.make(text) else { return }
        if let last = lastSpoken, last.text == said, last.answer != answer { return }
        lastSpoken = (said, answer)
        speaker.speak(said)
    }

    /// Where ink may land: the target app's windows (the process the capture
    /// is bound to), else the frame's area. Global points.
    func inkClip(_ m: Mapping?) -> [CGRect]? {
        if config.targetApp != nil {
            guard let pid = capturer?.bound?.pid else { return m.map { [Self.area($0)] } ?? [] }
            return ScreenCapturer.windowBounds(pid: pid).map { CGRect(x: $0.x, y: $0.y, width: $0.w, height: $0.h) }
        }
        return m.map { [Self.area($0)] }
    }

    static func area(_ m: Mapping) -> CGRect {
        CGRect(x: m.display.x, y: m.display.y, width: m.display.widthPt, height: m.display.heightPt)
    }

    /// Point and draw lines: what they show, in global points (pure, testable).
    /// `area`: the element's frame for `#N` lines; `bounds`: its display.
    static func mark(for c: Command, mapping m: Mapping?, area: CGRect? = nil, at center: CGPoint? = nil,
                     bounds: CGRect? = nil) -> GuideMark? {
        func g(_ x: Int, _ y: Int) -> CGPoint? { m.map { let p = $0.toGlobal(Double(x), Double(y)); return CGPoint(x: p.x, y: p.y) } }
        switch c {
        case .pointAt(let x, let y, let label):
            guard let p = g(x, y) else { return nil }
            return GuideMark(kind: "point", point: p, rect: CGRect(origin: p, size: .zero), label: label)
        case .pointElement(_, let label):
            guard let p = center else { return nil }
            return GuideMark(kind: "point", point: p, rect: area ?? CGRect(origin: p, size: .zero), label: label)
        case .draw(let d):
            guard let place = DrawGeometry.place(d, mapping: m, element: d.element != nil ? area : nil, bounds: bounds) else {
                return d.shape == .answer || d.shape == .erase ? GuideMark(kind: d.shape.rawValue, label: d.text ?? d.id) : nil
            }
            let point = d.shape == .arrow || d.shape == .line ? place.points.last : place.anchor
            return GuideMark(kind: d.shape.rawValue, point: point, rect: place.rect, label: d.text)
        case .clearInk:
            return GuideMark(kind: "clear")
        default:
            return nil
        }
    }

    /// Show a point or `clear`. The overlay flies, the real pointer never moves.
    /// Draw lines go through `runDraw`, which can refuse them.
    func show(_ c: Command, mapping: Mapping?, outcome out: ExecOutcome) {
        guard let mark = Self.mark(for: c, mapping: mapping, area: out.area, at: out.cursor) else { return }
        events.guide(mark)
        guard let o = overlay else { return }
        let store = o.drawing.store
        let now = BuddyModel.now
        switch mark.kind {
        case "clear":
            o.model.clearInk()
            store.clear(byUser: false)
        case "point":
            guard let p = mark.point else { return }
            o.model.point(to: p)
            var below = p.y + 34  // under the companion, which lands on the point
            if let r = mark.rect, r.width > 2, r.height > 2 {  // an element: outline it too
                try? store.add(DrawItem(spec: DrawSpec(shape: .box), place: DrawPlacement(rect: r.insetBy(dx: -4, dy: -4)), start: now))
                below = max(below, r.maxY + 8)
            }
            if let label = mark.label, !label.isEmpty {
                try? store.add(DrawItem(spec: DrawSpec(shape: .label, text: label),
                                        place: DrawPlacement(rect: CGRect(origin: p, size: .zero), anchor: CGPoint(x: p.x, y: below)),
                                        start: now))
            }
        default:
            break
        }
    }

    /// A draw line: place it, check it (drawing paused, password fields,
    /// limits), show it, then acknowledge. A refusal is an ordinary error
    /// (draw_secure_field, draw_limit, draw_paused); the brain only tells the
    /// model, the run goes on.
    func runDraw(_ cmd: WireCommand, _ spec: DrawSpec, mapping: Mapping?, element: (node: AXNode, frame: CGRect)?, ticket: UUID) {
        func done(_ out: ExecOutcome) { if generation == ticket { finish(cmd, out) } }
        guard let o = overlay else {
            done(ExecOutcome(ok: true, via: "overlay", postedAt: clock.now()))
            return
        }
        let store = o.drawing.store
        if spec.shape == .erase {
            if let name = spec.id {
                store.erase(name: name)
            } else if let place = DrawGeometry.place(spec, mapping: mapping) {
                store.erase(touching: place.rect)
            }
            events.guide(GuideMark(kind: "erase", label: spec.id))
            done(ExecOutcome(ok: true, via: "overlay", postedAt: clock.now()))
            return
        }
        let pointer = Displays.pointer
        let displays = Displays.all()
        var guess = pointer
        if let e = element {
            guess = CGPoint(x: e.frame.midX, y: e.frame.midY)
        } else if let m = mapping, spec.nums.count >= 2 {
            let g = m.toGlobal(Double(spec.nums[0]), Double(spec.nums[1]))
            guess = CGPoint(x: g.x, y: g.y)
        }
        let bounds = OverlayGeometry.display(for: guess, in: displays).map(OverlayGeometry.frame(of:))
        let placed = DrawGeometry.place(spec, mapping: mapping, element: element?.frame, bounds: bounds)
            ?? (spec.shape == .answer ? DrawPlacement(rect: CGRect(origin: pointer, size: .zero), anchor: pointer) : nil)
        guard let place = placed else {
            done(ExecOutcome(ok: false, error: "no_frame_mapping", via: "none"))
            return
        }
        if store.paused {
            done(ExecOutcome(ok: false, error: "draw_paused: the user turned drawing off", via: "none"))
            return
        }
        let target = config.targetApp
        let free = spec.shape == .answer && spec.nums.isEmpty && element == nil
        let center = CGPoint(x: place.rect.midX, y: place.rect.midY)
        // An answer in words needs nothing from the screen: it never waits for a slow read.
        (free ? DispatchQueue.main : axWork).async { [weak self] in
            // The window it sits on (it follows that window), and that app's
            // password fields: frames only, never values, never sent.
            guard let self else { return }
            let pid = target.flatMap { Apps.find($0)?.processIdentifier } ?? element?.node.pid
            let found = free ? (window: nil, fields: []) : self.drawLookup(center, pid, element == nil)
            let win = found.window
            let covers = SecureFields.covers(place, shape: spec.shape, fields: found.fields)
            DispatchQueue.main.async {
                guard self.generation == ticket else { return }
                if covers {
                    done(ExecOutcome(ok: false, error: "draw_secure_field: never drawn over a password field", via: "none"))
                    return
                }
                var start = BuddyModel.now
                var drawTime = 0.45
                if spec.shape.isInk || spec.shape == .stroke {
                    let speed = Double(spec.speed ?? (spec.shape == .marker ? 900 : spec.shape == .stroke ? 1400 : 700))
                    drawTime = Polyline.duration(place.points, speed: speed)
                    if spec.shape.isInk { start += o.model.trace(place.points, duration: drawTime) }
                }
                let item = DrawItem(spec: spec, place: place, start: start, drawTime: drawTime, window: win?.id,
                                    onElement: element != nil)
                do {
                    try store.add(item, element: element?.node)
                } catch DrawError.limit(let why) {
                    done(ExecOutcome(ok: false, error: why, via: "none"))
                    return
                } catch {
                    done(ExecOutcome(ok: false, error: "draw_limit", via: "none"))
                    return
                }
                if let w = win { o.drawing.anchor(window: w.id, origin: w.origin) }
                self.events.guide(GuideMark(kind: spec.shape.rawValue,
                                            point: spec.shape == .arrow || spec.shape == .line ? place.points.last : place.anchor,
                                            rect: place.rect, label: spec.text))
                if spec.shape == .answer, let words = spec.text { self.speak(words, answer: true) }
                done(ExecOutcome(ok: true, via: "overlay", postedAt: self.clock.now(), cursor: place.anchor))
            }
        }
    }

    // MARK: - Commands

    /// Letting go of a held key or button is safe at any time.
    static func letsGo(_ cmd: WireCommand) -> Bool {
        if case .release? = CommandParser.parse(cmd.line)?.command { return true }
        return false
    }

    /// Run queued commands one at a time; acknowledge each.
    func pump() {
        guard inFlight == nil, !queue.isEmpty else { return }
        let cmd = queue.removeFirst()
        inFlight = cmd
        busy = true
        if away, !Self.letsGo(cmd) {
            finish(cmd, ExecOutcome(ok: false, error: Self.heldAway, via: "none"))
            return
        }
        // The user can see that Open PA acts, and Stop it.
        if IndicatorWatch.check(.command) { events.log("indicator miss: cmd \(id: cmd.cmd_id), \(public: IndicatorWatch.counts)") }
        // An Insert's `type` line, checked before any backend is picked.
        if insertPending, case .type? = CommandParser.parse(cmd.line)?.command {
            insertPending = false
            let mode = cmd.mode.flatMap(InputMode.init(rawValue:)) ?? config.mode
            if let refusal = Self.insertRefusal(mode: mode, targetApp: config.targetApp, targetFrontmost: targetFrontmost()) {
                finish(cmd, ExecOutcome(ok: false, error: refusal, via: "none"))
                return
            }
        }
        guard let backend = backend(for: cmd) else {
            finish(cmd, ExecOutcome(ok: false, error: "mode_unavailable", via: "none"))
            return
        }
        let ticket = generation
        let mapping = cmd.frame_seq.flatMap { frames[$0] } ?? latest
        let parsed = CommandParser.parse(cmd.line, width: mapping?.shotW, height: mapping?.shotH)
        guard let p = parsed, let command = p.command else {
            var reason = "unparsed"
            if case .rejected(let r)? = parsed?.result { reason = r }
            finish(cmd, ExecOutcome(ok: false, error: "bad_command: \(reason)", via: "none"))
            return
        }
        // Drive with no shared app: Open PA in front would take this line's
        // keys or clicks. Give the keyboard back to the user's app first.
        if let back = openpaInFront(command, backend: backend) {
            giveBack(cmd, to: back, ticket: ticket)
            return
        }
        // The same with the command box holding the keyboard while the user's app is in front.
        if boxHoldsKeys(command, backend: backend) {
            releaseBox(cmd, ticket: ticket)
            return
        }
        if command.element != nil {
            runElement(cmd, command, backend: backend, ticket: ticket)
            return
        }
        if case .copyRegion = command {
            // No screen point to act on, so no stale check: the picture is the
            // frame region the model chose, cut by the brain.
            finish(cmd, backend.copyPicture(cmd.image.flatMap { Data(base64Encoded: $0.png) }))
            return
        }
        // inspect posts no input, and the brain cuts its zoom from the turn's
        // own frame: a screen that changed since is not a reason to fail it
        // (public #938).
        let readsItsFrame: Bool = { if case .inspect = command { return true } else { return false } }()
        if !readsItsFrame, let pt = command.point {
            noteLayout()
            if goneThrough > 0, cmd.frame_seq ?? lastFrameSeq <= goneThrough {
                finish(cmd, ExecOutcome(ok: false, error: "stale_target", via: "none",
                                        observed: ["detail": "the displays changed since that picture; nothing was clicked"]))
                return
            }
            let now = clock.now()
            var stale = history.isStale(seq: cmd.frame_seq, now: now, point: pt)
            // A drag picks up at command.point but releases at a second target.
            if case .drag(_, _, let x, let y) = command {
                stale = stale || history.isStale(seq: cmd.frame_seq, now: now, point: (x, y))
            }
            // An open menu changes the screen around its items as the pointer
            // moves over it: a click on one of its items is not stale for
            // that, when the menu was already open on the line's frame (the
            // last focus read before it was in that menu) and the item under
            // the point is still the one there on that frame. A menu that
            // opened after the frame was never seen: its items may sit
            // elsewhere (real-119 r119g: "click the select, click Dark" in one
            // batch pressed Automatic). And a long menu that scrolled, a
            // type-select or a rebuilt menu can put another item, say Move
            // to Trash, under the point. The item is read again through
            // Accessibility when it is pressed (Executor.openMenuItemAt).
            if stale, case .click = command, let seq = cmd.frame_seq, let m = frames[seq] ?? latest,
               let shown = history.entries.last(where: { $0.seq == seq })?.ts {
                let g = m.toGlobal(Double(pt.x), Double(pt.y))
                let at = CGPoint(x: g.x, y: g.y)
                if let item = backend.openMenuItemAt(at), let menu = menuOfItem(item),
                   let seen = focusGuard.lastRead(atOrBefore: shown), seen.container == menu,
                   Self.menuItemUnchanged(now: titleOfItem(item),
                                          atFrame: [frameMenuItems[seq]?.first(where: { $0.rect.contains(CGPoint(x: pt.x, y: pt.y)) })?.title,
                                                    menuSnapshots.last(where: { $0.t <= shown && $0.snapshot.menu == menu })?.snapshot.title(at: at)]) {
                    stale = false
                }
            }
            if stale {
                finish(cmd, ExecOutcome(ok: false, error: "stale_target", via: "none"))
                return
            }
        }
        // Never block the serial input queue (and therefore Stop) on a wait.
        if case .wait(let ms) = command {
            DispatchQueue.main.asyncAfter(deadline: .now() + .milliseconds(ms)) { [weak self] in
                guard let self, self.generation == ticket else { return }
                self.finish(cmd, ExecOutcome(ok: true, via: "noop", postedAt: self.clock.now()))
            }
            return
        }
        if command.isShow {
            // Point and ink: the executor checks the mode (and posts nothing),
            // then the overlay shows it; the ack does not wait for the flight.
            let out = backend.execute(command, mapping: mapping)
            if out.ok, case .draw(let d) = command {
                runDraw(cmd, d, mapping: mapping, element: nil, ticket: ticket)
                return
            }
            if out.ok { show(command, mapping: mapping, outcome: out) }
            finish(cmd, out)
            return
        }
        // The action runs now; the pointer flies to the target alongside it.
        if let pt = command.point, let m = mapping, let o = overlay, config.flyToTargets {
            let g = m.toGlobal(Double(pt.x), Double(pt.y))
            o.model.fly(to: CGPoint(x: g.x, y: g.y))
        }
        let recheck = focusCheck(cmd, command, backend: backend)
        let point = globalPoint(command, cmd)
        work.async { [weak self] in
            // Stopped while this waited on the queue: post nothing.
            guard let self, self.generation == ticket else { return }
            // Return or Space: re-read focus right before posting. In a new
            // sheet, dialog or window since the gate's read: post nothing.
            if let check = recheck, !check.allowsNow() {
                let refused = Self.focusMoved()
                DispatchQueue.main.async {
                    guard self.generation == ticket else { return }
                    self.finish(cmd, refused)
                }
                return
            }
            let out = self.undoMoved(cmd, command, element: nil, point: point)
                ?? backend.execute(command, mapping: mapping, confirmed: cmd.confirmed == true, activate: cmd.activate == true)
            DispatchQueue.main.async {
                guard self.generation == ticket else { return }
                // The one Background line that changes what the keyboard reaches.
                if out.ok, cmd.activate == true, self.config.mode == .background,
                   ["app", "folder"].contains(out.observed["open"] ?? "") {
                    self.events.log("cmd \(cmd.cmd_id): background open brought it forward (activate)")
                }
                self.settle(cmd, command, out, ticket: ticket)
            }
        }
    }

    /// The focus check before a Return or Space line posts (`FocusGuard`),
    /// taken on the main thread: the app to re-read, and the focus reads the
    /// gate could have used, from the last one before the line's frame (else
    /// before the previous command finished). nil for other lines, and for
    /// dry-run, which posts nothing.
    struct FocusCheck {
        let app: NSRunningApplication?
        let guardReads: FocusGuard<AXContainer>
        let since: Double
        let read: (NSRunningApplication?) -> AXContainer?
        var readOpener: (NSRunningApplication?) -> AXContainer? = { _ in nil }
        /// Reads focus now (call it on the executor queue) and compares.
        func allowsNow() -> Bool {
            let fresh = read(app)
            if guardReads.allows(fresh, since: since) { return true }
            // Only when that failed: the open menu of the focused pop-up.
            guard let opener = readOpener(app) else { return false }
            return guardReads.allows(fresh, since: since, opener: opener)
        }
    }

    func focusCheck(_ cmd: WireCommand, _ command: Command, backend: Executor) -> FocusCheck? {
        guard FocusGuard<AXContainer>.guards(command), backend !== simulation, backend.mode != .dryRun else { return nil }
        let frameTime = cmd.frame_seq.flatMap { seq in history.entries.last(where: { $0.seq == seq })?.ts }
        return FocusCheck(app: AXSearch.app(target: config.targetApp, bound: capturer?.bound), guardReads: focusGuard,
                          since: frameTime ?? lastFinishedAt ?? -Double.infinity, read: readFocusContainer,
                          readOpener: readFocusOpener)
    }

    static func focusMoved() -> ExecOutcome {
        var out = ExecOutcome(ok: false, error: "stale_target", via: "none")
        out.localNote = "focus moved to a new sheet, dialog or window; nothing pressed"
        return out
    }

    // MARK: - Drive: Open PA in front at an action

    /// The app Open PA should give the keyboard back to: the last app other
    /// than Open PA that became active (set by the app). Nil: none known.
    public var appToGiveBack: () -> pid_t? = { nil }
    var ownPID: pid_t = ProcessInfo.processInfo.processIdentifier
    var frontPID: () -> pid_t? = { Apps.frontmost?.processIdentifier }
    var activateApp: (pid_t) -> Bool = { NSRunningApplication(processIdentifier: $0)?.activate() ?? false }
    var giveBackWait: TimeInterval = 1.0
    var giveBackPoll: TimeInterval = 0.02
    var giveBackAfter: (TimeInterval, @escaping () -> Void) -> Void = { delay, run in
        DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: run)
    }
    /// Once per `giveBackEvery`: an app that will not come forward is not
    /// asked again for every line (the lines then run as before).
    var lastGiveBack: Double?
    static let giveBackEvery: Double = 10

    static let openpaWasInFront = ExecOutcome(
        ok: false, error: "stale_target", via: "none",
        observed: ["detail": "Open PA was in front; the app the user was in is in front again, nothing was posted"])

    /// Lines whose keys or pointer go to the app in front in Drive.
    static func postsToFront(_ c: Command) -> Bool {
        switch c {
        case .move, .click, .double, .drag, .scroll, .type, .press, .hold, .holdMouse,
             .pressElement, .typeElement, .focusElement:
            return true
        default:
            return false
        }
    }

    /// The app to bring back, when a Drive line with no shared app would go
    /// to Open PA itself: Open PA in front (its command box, or macOS
    /// activating it late after the box asked), a known other app, and no
    /// such attempt in the last `giveBackEvery` seconds.
    func openpaInFront(_ command: Command, backend: Executor) -> pid_t? {
        guard backend.mode == .drive, config.targetApp == nil, Self.postsToFront(command),
              frontPID() == ownPID, let back = appToGiveBack(), back != ownPID else { return nil }
        if let t = lastGiveBack, clock.now() - t < Self.giveBackEvery { return nil }
        return back
    }

    /// Bring `back` forward, wait until it is in front (or `giveBackWait`),
    /// send a fresh client.state, and refuse the line with `stale_target`:
    /// the brain planned it with Open PA in front, so it looks again.
    func giveBack(_ cmd: WireCommand, to back: pid_t, ticket: UUID) {
        lastGiveBack = clock.now()
        events.log("cmd \(id: cmd.cmd_id): Open PA was in front; giving the keyboard back")
        guard activateApp(back) else {
            reportStateNow { [weak self] in self?.finishIfCurrent(cmd, Self.openpaWasInFront, ticket: ticket) }
            return
        }
        let deadline = clock.now() + giveBackWait
        func poll() {
            guard generation == ticket else { return }
            if frontPID() == back || !(clock.now() < deadline) {
                reportStateNow { [weak self] in self?.finishIfCurrent(cmd, Self.openpaWasInFront, ticket: ticket) }
                return
            }
            giveBackAfter(giveBackPoll) { poll() }
        }
        poll()
    }

    // MARK: - Drive: the command box holds the keyboard at a key line

    /// The command box, a non-activating panel, is the key window (set by
    /// the app). Replaceable in tests.
    public var commandBoxHasKeyboard: () -> Bool = { CommandBoxKeyboard.shared.held }
    /// Closes the command box (set by the app); the app in front then has the keyboard again.
    public var closeCommandBox: () -> Void = {}

    static let commandBoxHadKeyboard = ExecOutcome(
        ok: false, error: "stale_target", via: "none",
        observed: ["detail": "the Open PA command box had the keyboard; it was closed, nothing was posted"])

    /// Lines whose keys go to the key window in Drive. Clicks are not among
    /// them: a click on another app's window takes the keyboard from the box
    /// by itself, and one on the box is refused by the executor.
    static func postsKeys(_ c: Command) -> Bool {
        switch c {
        case .type, .press, .hold, .typeElement:
            return true
        default:
            return false
        }
    }

    /// A Drive key line with no shared app while the command box has the
    /// keyboard (the user opened it during a task, Open PA not in front):
    /// its keys would type into the box. Once per `giveBackEvery`, as
    /// `openpaInFront`; after that the executor still refuses such keys.
    func boxHoldsKeys(_ command: Command, backend: Executor) -> Bool {
        guard backend.mode == .drive, config.targetApp == nil, Self.postsKeys(command),
              commandBoxHasKeyboard() else { return false }
        if let t = lastGiveBack, clock.now() - t < Self.giveBackEvery { return false }
        return true
    }

    /// Close the box, send a fresh client.state, and refuse the line with
    /// `stale_target`, so the brain plans it again with the user's app keyed.
    func releaseBox(_ cmd: WireCommand, ticket: UUID) {
        lastGiveBack = clock.now()
        events.log("cmd \(id: cmd.cmd_id): the command box had the keyboard; closing it")
        closeCommandBox()
        reportStateNow { [weak self] in self?.finishIfCurrent(cmd, Self.commandBoxHadKeyboard, ticket: ticket) }
    }

    func finishIfCurrent(_ cmd: WireCommand, _ out: ExecOutcome, ticket: UUID) {
        guard generation == ticket else { return }
        finish(cmd, out)
    }

    /// What the brain gets for one command: `error` and `observed` only,
    /// never `localNote`.
    /// `press #N` and friends: resolve N in the table the brain named, then
    /// re-read and act on the executor's queue (never on the main thread).
    func runElement(_ cmd: WireCommand, _ command: Command, backend: Executor, ticket: UUID) {
        guard let ref = cmd.element, ref.n == command.element, let entry = tables.lookup(table: ref.table, n: ref.n) else {
            // An unknown or dropped table: the brain replans on a newer one.
            finish(cmd, ExecOutcome(ok: false, error: "stale_target", via: "none"))
            return
        }
        let mapping = latest, readIn = tableOwners[ref.table]
        if let o = overlay, let c = entry.snapshot.center, config.flyToTargets, !command.isShow {
            o.model.fly(to: CGPoint(x: c.x, y: c.y))
        }
        work.async { [weak self] in
            // Stopped while this waited on the queue: post nothing.
            guard let self, self.generation == ticket else { return }
            let out = self.undoMoved(cmd, command, element: entry.ref, point: nil)
                ?? backend.executeElement(command, node: entry.ref, expected: entry.snapshot, mapping: mapping,
                                          axOnly: cmd.ax_only == true, confirmed: cmd.confirmed == true, readIn: readIn)
            DispatchQueue.main.async {
                guard self.generation == ticket else { return }
                if out.ok, case .draw(let d) = command, let area = out.area {
                    self.runDraw(cmd, d, mapping: mapping, element: (entry.ref, area), ticket: ticket)
                    return
                }
                if out.ok, command.isShow { self.show(command, mapping: mapping, outcome: out) }
                self.settle(cmd, command, out, ticket: ticket)
            }
        }
    }

    func commandResult(_ cmd: WireCommand, _ out: ExecOutcome, undo: UndoOutcome? = nil) -> CommandResult {
        var obs = out.observedJSON
        if case .object(var o) = obs, !out.planned.isEmpty, config.mode == .dryRun {
            o["planned"] = .array(out.planned.prefix(12).map { .string($0.describe) })
            obs = .object(o)
        }
        return CommandResult(cmdID: cmd.cmd_id, ok: out.ok, at: out.postedAt ?? clock.now(), error: out.error, observed: obs,
                             // Refused before it reached the executor: nothing changed.
                             undo: undo ?? cmd.journal_id.map { UndoOutcome(id: $0, outcome: out.ok ? "unknown" : "failed") })
    }

    func finish(_ cmd: WireCommand, _ out: ExecOutcome, undo: UndoOutcome? = nil) {
        guard inFlight?.cmd_id == cmd.cmd_id else { return }  // NACKed meanwhile
        inFlight = nil
        busy = !queue.isEmpty
        lastRanCmd = cmd.cmd_id
        lastFinishedAt = clock.now()
        send(EventType.commandResults, CommandResults(results: [commandResult(cmd, out, undo: undo)]))
        // The local note may name another app: log and show it, never send it.
        // While the model may see Open PA the pill can land in a frame, so
        // it then shows the error without the name.
        if let note = out.localNote {
            events.log("cmd \(id: cmd.cmd_id): \(note)")
            if let o = overlay { o.model.showError(o.visibleToCapture ? "Blocked by another app" : note.text) }
        }
        events.commandDone(cmd, out)
        if !queue.isEmpty {
            DispatchQueue.main.async { [weak self] in self?.pump() }
        }
    }

    // MARK: - Stop paths

    func userInput(_ d: InputArbiter.Decision) {
        switch d {
        case .ignore: return
        case .interrupt: halt(nack: .userInput)
        case .killAll: userStop()
        }
    }

    /// Esc twice and the pill's Stop: the same stop, the same "Stopped" on
    /// screen. The brain answers the nack with "Paused", or with nothing when
    /// a touch already paused the task, so the client says it.
    public func userStop() {
        halt(nack: .escape)
        speechRun += 1
        let first = !stopped
        stopped = true
        overlay?.model.set(state: .paused, text: Self.stoppedLabel)
        if first { overlay?.model.say(Self.stoppedHint) }
    }

    static let stoppedLabel = "Stopped"
    static let stoppedHint = "Stopped. Talk or type a request to go on."

    /// Cancel pending work, release held input, tell the brain.
    func halt(nack scope: NackScope?) {
        let interruptPlan = scope == .userInput && config.interruptsOnInput && planning && !takeoverPending
        planning = false
        overlay?.model.cancelPreview()  // nothing previewed runs after a stop
        let ids = ([inFlight] + queue.map { Optional($0) }).compactMap { $0?.cmd_id }
        queue.removeAll()
        insertPending = false
        if scope == .escape {
            voice?.flush()
            escapePressed()
        }
        inFlight = nil
        busy = false
        generation = UUID()
        undo.stop()  // a capture answers "stopped"; a restore changes nothing more
        executor.askStop()  // a line half posted ends here, not at its end
        let released = work.sync {
            simulation.releaseAll()
            return executor.finishStop()
        }
        guard let scope else { return }
        if interruptPlan || !ids.isEmpty || scope == .escape || !released.isEmpty {
            if scope == .userInput { takeoverPending = true }
            send(EventType.inputNack, InputNack(scope: scope, cmdIDs: ids, released: released))
            events.log("nack \(public: scope.rawValue) cmds=\(ids: ids) released=\(released)")
        }
    }

    /// Release held keys and buttons if the process dies with them down.
    func installCrashRelease() {
        ClientSession.current = self
        atexit { ClientSession.current?.executor.releaseAll() }
        for sig in [SIGINT, SIGTERM, SIGHUP] {
            signal(sig) { s in
                ClientSession.current?.executor.releaseAll()
                signal(s, SIG_DFL)
                raise(s)
            }
        }
    }

    nonisolated(unsafe) static weak var current: ClientSession?
}
