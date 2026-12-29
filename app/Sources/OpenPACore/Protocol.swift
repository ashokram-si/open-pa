import Foundation

/// Client <-> brain wire contract (protocol v1).
public enum EventType {
    // client -> brain
    public static let sessionCreate = "session.create"
    public static let inputTextAppend = "input.text.append"
    public static let inputAudioEnd = "input.audio.end"
    public static let commandResults = "computer.command.results"
    public static let inputNack = "computer.input.nack"
    public static let taskActivate = "task.activate"
    public static let taskDismiss = "task.dismiss"
    public static let taskFinish = "task.finish"
    public static let confirmReply = "confirm.reply"
    /// The answer to `drive.request` (docs/PROTOCOL.md).
    public static let driveReply = "drive.reply"
    public static let clientState = "client.state"
    public static let mediaFrameMeta = "media.frame.meta"
    public static let liveStart = "live.start"
    public static let liveStop = "live.stop"
    public static let axResult = "ax.result"
    public static let axElements = "ax.elements"
    /// The user's local memory as short planner context ("" = none).
    public static let memorySet = "memory.set"
    public static let routinesSet = "routines.set"
    /// Type an answer into the focused field (safety gate and mode apply).
    public static let answerInsert = "answer.insert"
    /// The user cleared, dismissed or paused drawings, or one moved (docs/draw.md).
    public static let drawEvent = "draw.event"
    /// Undo (docs/architecture.md, "New messages"; capability `undo`): the old
    /// value before an action, the answer to a restore, and what the user asks for.
    public static let undoPrepared = "undo.prepared"
    public static let undoRestored = "undo.restored"
    /// How a reminder ended up in the system, or out of it.
    public static let reminderAnswer = "reminder.answer"
    public static let screenText = "screen.text"
    public static let undoRequest = "undo.request"
    public static let undoKeep = "undo.keep"
    public static let taskAgain = "task.again"
    public static let receiptGet = "receipt.get"
    /// The screen was locked or another user took over, or the user is back.
    public static let screenLock = "screen.lock"
    /// The user's Continue for a task that waited since then.
    public static let taskContinue = "task.continue"
    /// Run the sample-files demo: no AI, only its own folder.
    public static let undoPreview = "undo.preview"
    public static let demoStart = "demo.start"
    /// The AI list (protocol/README.md, "AI providers"): Settings > Models.
    public static let providersList = "providers.list"
    public static let providersSet = "providers.set"
    public static let providersConsent = "providers.consent"
    public static let providersCheck = "providers.check"
    public static let ollamaPull = "ollama.pull"
    public static let ollamaCancel = "ollama.cancel"
    // brain -> client
    public static let liveState = "live.state"
    public static let liveTranscript = "live.transcript"
    public static let liveActivity = "live.activity"
    public static let axQuery = "ax.query"
    public static let speechHeard = "speech.heard"
    public static let sessionCreated = "session.created"
    public static let labelUpdated = "computer.label.updated"
    public static let commands = "computer.commands"
    public static let safetyStarted = "computer.safety.started"
    public static let safetyFinished = "computer.safety.finished"
    public static let confirmRequest = "confirm.request"
    /// Background: may this one task run in Drive? A timeout is a no.
    public static let driveRequest = "drive.request"
    /// The brain heard a spoken or typed answer: close the card.
    public static let driveAnswered = "drive.answered"
    /// A task's Drive grant started (active true) or ended (active false).
    public static let driveTask = "drive.task"
    public static let inkDraw = "ink.draw"
    public static let say = "say"
    /// The words of a say line still streaming (to clients that send `say.stream`); the `say` that follows replaces them.
    public static let sayPartial = "say.partial"
    public static let taskUpdated = "task.updated"
    public static let clockReport = "clock.report"
    public static let modelCall = "model.call"
    public static let error = "error"
    public static let providersState = "providers.state"
    public static let providersChecked = "providers.checked"
    public static let providersNotice = "providers.notice"
    public static let ollamaProgress = "ollama.progress"
    public static let undoPrepare = "undo.prepare"
    public static let undoRestore = "undo.restore"
    public static let reminderAsk = "reminder.ask"
    public static let screenTextGet = "screen.text.get"
    public static let undoReport = "undo.report"
    public static let undoRecover = "undo.recover"
    public static let taskHold = "task.hold"
    public static let receiptShow = "receipt.show"
}

/// `{"type", "id", "session", "ts", "data"}`.
public struct Envelope: Codable, Equatable, Sendable {
    public var type: String
    public var id: String
    public var session: String?
    public var ts: Double
    public var data: JSONValue

    public init(type: String, id: String = Envelope.newID(), session: String? = nil, ts: Double, data: JSONValue = [:]) {
        self.type = type
        self.id = id
        self.session = session
        self.ts = ts
        self.data = data
    }

    public static func newID() -> String {
        "evt_" + UUID().uuidString.replacingOccurrences(of: "-", with: "").prefix(20).lowercased()
    }

    public func encoded() throws -> String {
        let enc = JSONEncoder()
        enc.outputFormatting = [.sortedKeys, .withoutEscapingSlashes]
        return String(decoding: try enc.encode(self), as: UTF8.self)
    }

    public static func decode(_ text: String) throws -> Envelope {
        try JSONDecoder().decode(Envelope.self, from: Data(text.utf8))
    }

    /// Decode `data` into a typed payload.
    public func payload<T: Decodable>(_ type: T.Type) throws -> T { try data.decode(type) }
}

// MARK: - Typed payloads (client -> brain)

public struct DisplayInfo: Codable, Equatable, Sendable {
    public var id: UInt32
    public var width_pt: Double
    public var height_pt: Double
    public var scale: Double
    public var origin: [Double]  // [x, y] in Quartz global points (top-left origin)

    public init(id: UInt32, widthPt: Double, heightPt: Double, scale: Double, originX: Double, originY: Double) {
        self.id = id
        self.width_pt = widthPt
        self.height_pt = heightPt
        self.scale = scale
        self.origin = [originX, originY]
    }
}

public enum InputMode: String, Codable, CaseIterable, Sendable {
    case dryRun = "dry-run"
    case background
    case drive
    /// Explain, point and draw; never act. The executor refuses every acting
    /// command in this mode (Command.isGuideSafe) and posts no OS event.
    case guide
}

public struct SessionCreate: Codable, Equatable, Sendable {
    public var client: String
    public var displays: [DisplayInfo]
    public var modes: [String]
    public var mode: String
    public var input_backend: String
    public var target_app: String?
    /// "screen" (whole display) or "app" (Private mode: only target_app's windows).
    public var capture: String?
    /// false: the user turned confirmations off; the brain asks only before
    /// quitting an app or closing a window or tab.
    public var confirmations: Bool?
    /// Optional features this client implements: "ax.query", "live", "voice.out",
    /// "draw" (shapes, ink and the answer card), "draw.visible" (drawings are in the frames).
    public var capabilities: [String]?
    /// Always "macos". Without it a brain takes its own OS, so a brain on a
    /// Windows PC would plan Windows shortcuts and check Windows key combos
    /// for this Mac (Cmd+Delete would not ask).
    public var platform: String?
    /// "settings": a connection for the AI list only, with no screen, voice or task.
    public var purpose: String?

    /// The settings connection: it can receive nothing about the user, so it
    /// may open before the first yes.
    public static func settings() -> SessionCreate {
        var c = SessionCreate(displays: [], mode: .dryRun, inputBackend: "none", capabilities: ["providers"])
        c.purpose = "settings"
        return c
    }

    public init(client: String = OpenPA.clientName, displays: [DisplayInfo], mode: InputMode, inputBackend: String, targetApp: String? = nil,
                capture: CaptureMode = .defaultMode, confirmations: Bool = true,
                capabilities: [String]? = OpenPA.capabilities) {
        self.client = client
        self.displays = displays
        self.modes = mode == .dryRun ? ["dry-run"] : ["dry-run", mode.rawValue]
        self.mode = mode.rawValue
        self.input_backend = inputBackend
        self.target_app = targetApp
        self.capture = capture.rawValue
        self.confirmations = confirmations ? nil : false
        self.capabilities = capabilities
        self.platform = "macos"
    }
}

// MARK: - The AI list (protocol/README.md: AI providers)

/// One provider's settings, or the order. Only fields that are set are sent.
/// The brain treats a missing field as "leave it".
public struct ProvidersSet: Codable, Equatable, Sendable {
    public var id: String?
    public var order: [String]?
    public var enabled: Bool?
    public var model: String?
    public var usd_per_day: Double?
    public var usd_in: Double?
    public var usd_out: Double?
    public var base_url: String?
    public var tier: String?
    public var region_ok: Bool?
    public var vision: Bool?
    /// May free models be asked whose company may keep and train on what is sent?
    public var training: Bool?

    public init(id: String? = nil, order: [String]? = nil, enabled: Bool? = nil, model: String? = nil, usdPerDay: Double? = nil,
                usdIn: Double? = nil, usdOut: Double? = nil, baseURL: String? = nil, tier: String? = nil, regionOK: Bool? = nil, training: Bool? = nil) {
        self.id = id
        self.order = order
        self.enabled = enabled
        self.model = model
        self.usd_per_day = usdPerDay
        self.usd_in = usdIn
        self.usd_out = usdOut
        self.base_url = baseURL
        self.tier = tier
        self.region_ok = regionOK
        self.training = training
    }
}

/// The user read `receiver` and said yes, or takes it back.
public struct ProvidersConsent: Codable, Equatable, Sendable {
    public var id: String
    public var receiver: String?
    public var accept: Bool
    public init(id: String, receiver: String? = nil, accept: Bool) {
        self.id = id
        self.receiver = receiver
        self.accept = accept
    }
}

public struct ProvidersCheck: Codable, Equatable, Sendable {
    public var id: String
    /// Also send ChatGPT one short question: only on a press of Try it.
    public var ask: Bool?
    public init(id: String, ask: Bool? = nil) {
        self.id = id
        self.ask = ask
    }
}

/// `agreed_gb`: the size the user saw before saying yes.
public struct OllamaPull: Codable, Equatable, Sendable {
    public var model: String
    public var agreed_gb: Double
    public init(model: String, agreedGB: Double) {
        self.model = model
        self.agreed_gb = agreedGB
    }
}

/// One AI of the user's list, as the brain sees it.
public struct AIRoute: Codable, Equatable, Sendable, Identifiable {
    public var id: String
    /// Who gets the screen, word for word what the user must read.
    public var receiver: String
    public var kind: String
    public var enabled: Bool
    public var ready: Bool
    /// "ready", "off", or what is missing in plain words.
    public var status: String
    public var accepted: Bool
    public var leaves_computer: Bool
    public var model: String
    public var vision: Bool
    public var needs_key: Bool
    public var has_key: Bool
    public var requests_today: Int
    public var requests_per_day: Int?
    public var usd_today: Double
    public var usd_per_day: Double?
    public var usd_in: Double?
    public var usd_out: Double?
    public var price_from: String?
    public var base_url: String?
    public var tier: String?
    public var region_ok: Bool
    /// Its free models may keep and train on what is sent. Nil: not a choice here.
    public var training: Bool?
    public var warning: String

    public init(id: String, receiver: String, kind: String, enabled: Bool, ready: Bool, status: String,
                accepted: Bool, leaves_computer: Bool, model: String, vision: Bool, needs_key: Bool, has_key: Bool,
                requests_today: Int, requests_per_day: Int? = nil, usd_today: Double, usd_per_day: Double? = nil,
                usd_in: Double? = nil, usd_out: Double? = nil, price_from: String? = nil, base_url: String? = nil,
                tier: String? = nil, region_ok: Bool, training: Bool? = nil, warning: String) {
        self.id = id
        self.receiver = receiver
        self.kind = kind
        self.enabled = enabled
        self.ready = ready
        self.status = status
        self.accepted = accepted
        self.leaves_computer = leaves_computer
        self.model = model
        self.vision = vision
        self.needs_key = needs_key
        self.has_key = has_key
        self.requests_today = requests_today
        self.requests_per_day = requests_per_day
        self.usd_today = usd_today
        self.usd_per_day = usd_per_day
        self.usd_in = usd_in
        self.usd_out = usd_out
        self.price_from = price_from
        self.base_url = base_url
        self.tier = tier
        self.region_ok = region_ok
        self.training = training
        self.warning = warning
    }
}

/// Hosted speech to text or Live, with its own yes.
public struct AIVoice: Codable, Equatable, Sendable, Identifiable {
    public var id: String
    public var job: String
    public var receiver: String
    public var accepted: Bool
    public var in_use: Bool
    public var key_env: String?
    public var requests_today: Int

    public init(id: String, job: String, receiver: String, accepted: Bool, in_use: Bool, key_env: String? = nil,
                requests_today: Int) {
        self.id = id
        self.job = job
        self.receiver = receiver
        self.accepted = accepted
        self.in_use = in_use
        self.key_env = key_env
        self.requests_today = requests_today
    }
}

public struct ProvidersState: Codable, Equatable, Sendable {
    /// This brain asks the list (started with `routes:`).
    public var active: Bool
    public var routes: [AIRoute]
    public var voice: [AIVoice]
    public var usual_requests: Int
    public var spending_unknown: Bool

    public init(active: Bool, routes: [AIRoute], voice: [AIVoice], usual_requests: Int, spending_unknown: Bool) {
        self.active = active
        self.routes = routes
        self.voice = voice
        self.usual_requests = usual_requests
        self.spending_unknown = spending_unknown
    }
}

public struct OllamaModel: Codable, Equatable, Sendable {
    public var name: String
    public var size_gb: Double
    public var vision: Bool
    public var fits: Bool

    public init(name: String, size_gb: Double, vision: Bool, fits: Bool) {
        self.name = name
        self.size_gb = size_gb
        self.vision = vision
        self.fits = fits
    }
}

public struct OllamaSuggestion: Codable, Equatable, Sendable {
    public var name: String
    public var size_gb: Double
    public var installed: Bool

    public init(name: String, size_gb: Double, installed: Bool) {
        self.name = name
        self.size_gb = size_gb
        self.installed = installed
    }
}

public struct ProvidersChecked: Codable, Equatable, Sendable {
    public var id: String
    public var status: String
    public var message: String
    public var memory_gb: Double?
    public var models: [OllamaModel]?
    public var suggested: OllamaSuggestion?

    public init(id: String, status: String, message: String, memory_gb: Double? = nil, models: [OllamaModel]? = nil,
                suggested: OllamaSuggestion? = nil) {
        self.id = id
        self.status = status
        self.message = message
        self.memory_gb = memory_gb
        self.models = models
        self.suggested = suggested
    }
}

public struct ProvidersNotice: Codable, Equatable, Sendable {
    public var code: String
    public var message: String

    public init(code: String, message: String) {
        self.code = code
        self.message = message
    }
}

public struct OllamaProgress: Codable, Equatable, Sendable {
    public var model: String
    public var state: String
    public var doing: String
    public var share: Double?
    public init(model: String, state: String, doing: String, share: Double? = nil) {
        self.model = model
        self.state = state
        self.doing = doing
        self.share = share
    }
    public var running: Bool { state == "downloading" }
}

// MARK: - Live mode (README: Live mode)

/// Live backends the app may start. Untested ones (the Qwen Omni stub) and
/// the offline fake stay reachable from `openpa-client` for development only.
public enum LiveProviders {
    public static let appDefault = "gemini-live:gemini-live-1"
    public static let appVendors: Set<String> = ["gemini-live", "gemini", "gemini-duplex", "openai-realtime", "realtime", "openai"]

    /// `spec` when the app may use it, else the default.
    public static func forApp(_ spec: String?) -> String {
        guard let s = spec, let vendor = s.split(separator: ":").first.map(String.init),
              appVendors.contains(vendor.lowercased()) else { return appDefault }
        return s
    }
}

/// A speech model the brain can run on this Mac (src/openpa/audio/local_speech.py).
public struct LocalSpeechModel: Equatable, Sendable, Identifiable {
    public let id: String  // the brain's --stt spec
    public let name: String
    public let size: String
    public let note: String

    public static let all: [LocalSpeechModel] = [
        .init(id: "parakeet:v3", name: "Parakeet v3", size: "670 MB",
              note: "Accurate and quick, 25 European languages. Uses about 1.3 GB of memory."),
        .init(id: "canary:180m-flash", name: "Canary 180M Flash", size: "580 MB",
              note: "Fastest, but misses more words. English, French, German or Spanish. Uses your Mac's language by default."),
        .init(id: "whisper:small", name: "Whisper Small", size: "250 MB",
              note: "Smallest, 99 languages. About 2 s a sentence on an Intel Mac; weak on single words."),
        .init(id: "whisper:turbo", name: "Whisper Turbo", size: "1.1 GB",
              note: "Accurate, 99 languages. Slow without a recent Mac: about 10 s a sentence on Intel. Uses up to 4 GB of memory."),
    ]

    /// The saved choice, or nil when it names no model here.
    public static func named(_ id: String?) -> LocalSpeechModel? { all.first { $0.id == id } }

    /// `speech-model status` lines: "<spec> ready" or "<spec> missing".
    public static func status(line: String) -> (id: String, state: SpeechModelState)? {
        let parts = line.split(separator: " ").map(String.init)
        guard parts.count == 2, named(parts[0]) != nil, let s = SpeechModelState(line: parts[1]) else { return nil }
        return (parts[0], s)
    }
}

/// One line of `openpa speech-model install` output.
public enum SpeechModelState: Equatable, Sendable {
    case checking, unavailable, missing, ready
    case downloading(Double)
    case failed(String)

    public init?(line: String) {
        let parts = line.split(separator: " ", maxSplits: 1).map(String.init)
        switch parts.first {
        case "unavailable": self = .unavailable
        case "missing": self = .missing
        case "ready": self = .ready
        case "progress":
            guard parts.count == 2, let p = Double(parts[1]) else { return nil }
            self = .downloading(min(1, max(0, p)))
        case "error": self = .failed(parts.count == 2 ? parts[1] : "The speech model could not be installed.")
        default: return nil
        }
    }

    /// Why `openpa speech-model remove` failed, or nil when it removed the
    /// model (exit status 0). The tool prints `error <reason>` and exits 1
    /// when files stay behind; without such a line the reason is a general one.
    public static func removalError(succeeded: Bool, output: [String]) -> String? {
        if succeeded { return nil }
        for line in output.reversed() where line.hasPrefix("error ") {
            if case .failed(let why)? = SpeechModelState(line: line), !why.isEmpty { return why }
        }
        return "The speech model could not be removed."
    }
}

public struct LiveStart: Codable, Equatable, Sendable {
    public var provider: String?
    /// Play the live model's voice. Spoken replies are opt-in: the brain sends
    /// no voice unless this is true.
    public var speak: Bool?
    public init(provider: String? = nil, speak: Bool? = nil) {
        self.provider = provider
        self.speak = speak
    }
}

public struct LiveState: Codable, Equatable, Sendable {
    public var on: Bool
    public var provider: String?
    public var fps: Double?
    public var error: String?
}

public struct LiveTranscript: Codable, Equatable, Sendable {
    public var role: String  // user | agent
    public var text: String
    public var final: Bool?
}

public struct LiveActivity: Codable, Equatable, Sendable {
    public var who: String  // user | agent
    public var active: Bool
    public var interrupted: Bool?
}

public struct AXQuery: Codable, Equatable, Sendable {
    public var query_id: String
    public var app: String?
    /// True: answer with window rects only, no element walk.
    public var windows_only: Bool?
}

/// One actionable element, frame in screenshot pixels of the latest frame.
public struct AXElementInfo: Codable, Equatable, Sendable {
    public var role: String
    public var title: String?
    public var label: String?
    public var placeholder: String?
    public var id: String?
    public var value: String?
    public var x: Int
    public var y: Int
    public var w: Int
    public var h: Int
    /// Element-table id (`ax.elements` only).
    public var n: Int?
    /// false when the element is disabled (`ax.elements` only; omitted when enabled).
    public var enabled: Bool?
    /// AX help text (tooltip): the name of many icon buttons.
    public var help: String?
    /// For an element with no name: its nearest named ancestor (not a window).
    public var ancestor: String?
    /// The title and text of the sheet, dialog or alert it sits in.
    public var dialog: String?
    /// The open menu, popover, sheet or dialog it sits in (`ElementContext.layer`), on top of the app.
    public var layer: String?
    public init(role: String, title: String? = nil, label: String? = nil, placeholder: String? = nil, id: String? = nil, value: String? = nil,
                x: Int, y: Int, w: Int, h: Int, n: Int? = nil, enabled: Bool? = nil,
                help: String? = nil, ancestor: String? = nil, dialog: String? = nil, layer: String? = nil) {
        self.n = n
        self.layer = layer
        self.enabled = enabled
        self.help = help
        self.ancestor = ancestor
        self.dialog = dialog
        self.role = role
        self.title = title
        self.label = label
        self.placeholder = placeholder
        self.id = id
        self.value = value
        self.x = x
        self.y = y
        self.w = w
        self.h = h
    }
}

public struct AXResult: Codable, Equatable, Sendable {
    public var query_id: String
    public var app: String?
    public var elements: [AXElementInfo]
    /// The app's window rectangles [x, y, w, h] in frame pixels.
    public var windows: [[Int]]?
    /// [width, height] of the frame these pixel coordinates belong to.
    public var frame: [Int]?
    /// Rectangles [x, y, w, h] in frame pixels of every window that can put
    /// something in front of the app: its windows on every layer, alerts and
    /// system prompts; not the menu bar, the clock, the Dock or notifications.
    public var covers: [[Int]]?
    public init(queryID: String, app: String?, elements: [AXElementInfo], windows: [[Int]]? = nil, frame: [Int]? = nil,
                covers: [[Int]]? = nil) {
        query_id = queryID
        self.app = app
        self.elements = elements
        self.windows = windows
        self.frame = frame
        self.covers = covers
    }
}

/// `ax.elements`: the target app's numbered element table, pushed after the
/// frame it was read for. `unchanged: true` (no `elements`) says table
/// `table` still holds for frame `frame_seq`.
public struct AXElements: Codable, Equatable, Sendable {
    public var table: String
    public var frame_seq: UInt32
    public var frame: [Int]  // [w, h] of the frame the rects are in
    public var elements: [AXElementInfo]?
    public var truncated: Bool?
    public var unchanged: Bool?
    public init(table: String, frameSeq: UInt32, frame: [Int], elements: [AXElementInfo]?, truncated: Bool? = nil, unchanged: Bool? = nil) {
        self.table = table
        frame_seq = frameSeq
        self.frame = frame
        self.elements = elements
        self.truncated = truncated
        self.unchanged = unchanged
    }
}

public struct CommandResult: Codable, Equatable, Sendable {
    public var cmd_id: String
    public var ok: Bool
    public var at: Double
    public var error: String?
    public var observed: JSONValue?
    /// For a command that came with a `journal_id`: the new value and whether it happened.
    public var undo: UndoOutcome?

    public init(cmdID: String, ok: Bool, at: Double, error: String? = nil, observed: JSONValue? = nil, undo: UndoOutcome? = nil) {
        self.undo = undo
        self.cmd_id = cmdID
        self.ok = ok
        self.at = at
        self.error = error
        self.observed = observed
    }
}

public struct CommandResults: Codable, Equatable, Sendable {
    public var results: [CommandResult]
    public init(results: [CommandResult]) { self.results = results }
}

public enum NackScope: String, Codable, Sendable {
    case userInput = "user-input"
    case escape
    case permission
}

public struct InputNack: Codable, Equatable, Sendable {
    public var scope: NackScope
    public var cmd_ids: [String]
    public var released: [String]
    public init(scope: NackScope, cmdIDs: [String], released: [String]) {
        self.scope = scope
        self.cmd_ids = cmdIDs
        self.released = released
    }
}

/// A typed request. `replay: true` (History's "Replay in Dry-run") starts it
/// as a model task (origin "model"): a replayed title may be model text, so
/// it never becomes a remembered task or preference. Absent = typed by the user.
public struct InputTextAppend: Codable, Equatable, Sendable {
    public var text: String
    public var replay: Bool?
    public var routine_only: Bool? = nil
    /// The app's own transcript of a push to talk: handled as speech
    /// (protocol/README.md). The next three go only with it.
    public var spoken: Bool? = nil
    /// How sure the recognizer was of its least sure word, 0...1.
    public var confidence: Double? = nil
    /// The voice was cut off: still loud at the release, or the microphone went away.
    public var clipped: Bool? = nil
    /// What other recognizers on this Mac wrote for the same recording.
    public var alternatives: [String]? = nil
    public var pointer: ClientState.Point? = nil
    /// The user edited what was heard: the task those words started stops first.
    public var corrects: Bool? = nil
    public init(text: String, replay: Bool? = nil, routineOnly: Bool? = nil, spoken: Bool? = nil, confidence: Double? = nil, clipped: Bool? = nil,
                alternatives: [String]? = nil, pointer: ClientState.Point? = nil, corrects: Bool? = nil) {
        routine_only = routineOnly
        self.text = text
        self.replay = replay
        self.spoken = spoken
        self.confidence = confidence
        self.clipped = clipped
        self.alternatives = alternatives
        self.pointer = pointer
        self.corrects = corrects
    }
}

/// What push to talk heard. `run`: the request starts. `cut` and `unsure`:
/// nothing runs until the user fixes or confirms the text.
public struct SpeechHeard: Codable, Equatable, Sendable {
    public enum Status: String, Codable, Sendable { case run, cut, unsure }
    public var text: String
    public var status: Status
    /// The recognizer's own words when `text` is what they probably meant:
    /// the app asks "Undo that?" and Return says yes.
    public var heard: String?
    public init(text: String, status: Status, heard: String? = nil) {
        self.text = text
        self.status = status
        self.heard = heard
    }
}

/// The user (or the client) changed the model's drawings: cleared, dismissed,
/// moved with a window, paused or resumed. One feedback line for the planner.
public struct DrawEvent: Codable, Equatable, Sendable {
    public enum Kind: String, Codable, Sendable { case cleared, dismissed, moved, paused, resumed }
    public var kind: String
    public var ids: [String]?
    public var by: String?
    public init(kind: Kind, ids: [String] = [], byUser: Bool = true) {
        self.kind = kind.rawValue
        self.ids = ids.isEmpty ? nil : Array(ids.prefix(32))
        self.by = byUser ? "user" : "client"
    }
}

public struct ConfirmReply: Codable, Equatable, Sendable {
    public var confirm_id: String
    public var approved: Bool
    /// How the user answered: click, key or voice. Absent when nobody did
    /// (a time-out, a stop, a client without UI).
    public var by: String?
    public init(confirmID: String, approved: Bool, by: String? = nil) {
        self.confirm_id = confirmID
        self.approved = approved
        self.by = by
    }
}

public struct DriveReply: Codable, Equatable, Sendable {
    public var request_id: String
    public var approved: Bool
    public init(requestID: String, approved: Bool) {
        self.request_id = requestID
        self.approved = approved
    }
}

public struct ClientState: Codable, Equatable, Sendable {
    public struct Point: Codable, Equatable, Sendable {
        public var x: Double
        public var y: Double
        public init(x: Double, y: Double) { self.x = x; self.y = y }
    }
    /// The element with keyboard focus in the target app (the frontmost app
    /// without a target): what Space or Return would press. `context` is the
    /// title and text of the dialog around it. Never a field's value.
    public struct Focus: Codable, Equatable, Sendable {
        public var role: String
        public var title: String
        public var context: String?
        /// cmd_id of the last command the client had run when it read this focus.
        public var after_cmd: String?
        /// The bundle id of the app this focus was read in (capability
        /// `focus.bundle`): a read from the app in front before a switch never
        /// counts for the app in front now.
        public var bundle: String?
    }
    public var held: [String]
    public var frontmost_app: String?
    /// The bundle id of the app `frontmost_app` names, under the same rule.
    public var frontmost_bundle: String? = nil
    /// cmd_id of the last command that had finished when `frontmost_app` was read.
    public var front_after_cmd: String? = nil
    /// The bundle id of the app a key line would go to now (capability
    /// `focus.bundle`): in Background mode the app last acted on, which may
    /// be behind. The brain counts `ax_focus` only when its `bundle` is this.
    public var keys_bundle: String? = nil
    public var pointer: Point
    public var ax_focus: Focus?
    /// While the app holds every frame (a password field it cannot hide,
    /// or no Accessibility access): the reason, and since when (session clock).
    public var frames_held: String? = nil
    public var frames_held_since: Double? = nil
    public init(held: [String], frontmostApp: String?, pointerX: Double, pointerY: Double, axFocus: (role: String, title: String)? = nil,
                focusContext: String? = nil, focusAfterCmd: String? = nil, focusBundle: String? = nil) {
        self.held = held
        self.frontmost_app = frontmostApp
        self.pointer = Point(x: pointerX, y: pointerY)
        let context = focusContext.flatMap { $0.trimmingCharacters(in: .whitespaces).isEmpty ? nil : $0 }
        self.ax_focus = axFocus.map {
            Focus(role: $0.role, title: $0.title, context: context, after_cmd: focusAfterCmd, bundle: focusBundle)
        }
    }
}

public struct FrameMeta: Codable, Equatable, Sendable {
    public var seq: UInt32
    public var width: Int
    public var height: Int
    public var display: UInt32
    public var scale: Double
    public var changed_rect: [Int]?  // [x, y, w, h] in frame pixels; [] = unchanged (heartbeat)
    /// Screen area the frame shows, `[x, y, w, h]` in global points, when it is
    /// a crop (the target app's windows) rather than the whole display.
    public var region: [Double]?
    /// Target-app capture: the number of the app's windows in the frame. A
    /// change (a dialog or sheet opened) always matters, however small.
    public var windows: Int?
    /// When the pixels were captured (session clock, never after the frame's
    /// ts). The brain counts a frame captured after a command's `at` as
    /// showing it, even when the frame arrives before the acknowledgement.
    public var captured: Double?
    public init(seq: UInt32, width: Int, height: Int, display: UInt32, scale: Double, changedRect: [Int]?, region: [Double]? = nil,
                windows: Int? = nil, captured: Double? = nil) {
        self.seq = seq
        self.width = width
        self.height = height
        self.display = display
        self.scale = scale
        self.changed_rect = changedRect
        self.region = region
        self.windows = windows
        self.captured = captured
    }
}

// MARK: - Typed payloads (brain -> client)

public struct SessionCreated: Codable, Equatable, Sendable {
    public var routines: Bool? = nil
    public var session: String
    public var brain: String?
    public var provider: String?
    public var decider: String?
    /// The brain's speech-to-text spec. Absent from older brains.
    public var stt: String? = nil
    /// The brain's speech-to-text runs on this Mac (whisper-local). Absent from older brains.
    public var voice_local: Bool?
    /// Outside Live, no frame or app text leaves this Mac (egress.py
    /// screen_stays_local). Absent from older brains.
    public var screen_local: Bool? = nil
    /// The brain's half of the owner proof (BrainLaunch.ownerProof), only
    /// to the app that started it. Absent from any other brain.
    public var owner_proof: String? = nil
    /// The brain may send drive.request (the client sent capability drive.ask).
    public var drive_ask: Bool? = nil
    /// The brain follows observed.retargeted (capability target.switch).
    public var target_switch: Bool? = nil
    /// The brain keeps a journal and sends the undo and receipt messages.
    public var undo: Bool? = nil
}

public enum AgentLabel: String, Codable, CaseIterable, Sendable {
    case listening = "Listening"
    case thinking = "Thinking"
    case working = "Working"
    case paused = "Paused"
    case waiting = "Waiting for you"
    case idle = "Idle"
}

public struct LabelUpdated: Codable, Equatable, Sendable {
    public var label: String
    public var detail: String?
    public init(label: String, detail: String? = nil) {
        self.label = label
        self.detail = detail
    }
    public var known: AgentLabel { AgentLabel(rawValue: label) ?? .working }
}

public struct WireCommand: Codable, Equatable, Sendable {
    public struct Target: Codable, Equatable, Sendable {
        public var x: Double
        public var y: Double
        public var display: UInt32?
    }
    /// Element commands: the table the id was taken from.
    public struct ElementRef: Codable, Equatable, Sendable {
        public var table: String
        public var n: Int
        public init(table: String, n: Int) {
            self.table = table
            self.n = n
        }
    }
    /// `copy X Y W H`: the picture the brain cut from the frame, as a base64 PNG.
    public struct Picture: Codable, Equatable, Sendable {
        public var png: String
        public var width: Int?
        public var height: Int?
        public init(png: String, width: Int? = nil, height: Int? = nil) {
            self.png = png
            self.width = width
            self.height = height
        }
    }
    public var cmd_id: String
    public var line: String
    public var target: Target?
    public var mode: String?
    public var image: Picture?
    /// Newest frame seq the model had seen when it wrote this line.
    public var frame_seq: UInt32?
    public var element: ElementRef?
    /// The line took the brain's fast safety path: act through AX only, and
    /// refuse with `ax_focus_failed` rather than click or type at the
    /// element's centre when AX focus fails.
    public var ax_only: Bool?
    /// The user said yes to this line. The client types into a password
    /// field only with it (`secure_field` otherwise).
    public var confirmed: Bool?
    /// The task whose Drive grant this line runs under (mode drive in Background).
    public var task_id: String? = nil
    /// Background `open` of an app or folder only: bring it forward. The
    /// brain sets it on the one line of an open-only task (docs/PROTOCOL.md).
    public var activate: Bool?
    /// The journal row this action belongs to: the `id` of its `undo.prepare`.
    public var journal_id: String? = nil
    public init(cmdID: String, line: String, frameSeq: UInt32? = nil, mode: String? = nil, element: ElementRef? = nil,
                axOnly: Bool? = nil, confirmed: Bool? = nil, activate: Bool? = nil) {
        self.cmd_id = cmdID
        self.line = line
        self.frame_seq = frameSeq
        self.mode = mode
        self.element = element
        self.ax_only = axOnly
        self.confirmed = confirmed
        self.activate = activate
    }
}

public struct CommandsEvent: Codable, Equatable, Sendable {
    public var cmds: [WireCommand]
    public var turn: String?
    public var frame_seq: UInt32?
    public init(cmds: [WireCommand], turn: String? = nil, frameSeq: UInt32? = nil) {
        self.cmds = cmds
        self.turn = turn
        self.frame_seq = frameSeq
    }
}

public struct SafetyEvent: Codable, Equatable, Sendable {
    public var cmd_id: String
    public var risk: Double?
    public var outcome: String?
    public var reason: String?
    /// `computer.safety.started` for a line that acts at a point: where, in
    /// pixels of frame `frame_seq`. Feedback only (the overlay flies there).
    public var target: WireCommand.Target?
    public var frame_seq: UInt32?
    /// A second `computer.safety.finished` for a line that showed a target
    /// but was not sent after all (stale target, repeat guard, declined).
    public var withdrawn: Bool?
}

/// Names for the blanks of a sentence.
public typealias SaidBlanks = [String: String]

/// A sentence by its key in clients/app/locales, with names for its blanks.
/// The English text next to it is the fallback.
public struct Said: Codable, Equatable, Sendable {
    public var key: String
    public var with: SaidBlanks
    public init(key: String, with: SaidBlanks = [:]) {
        self.key = key
        self.with = with
    }
}

public struct SaidPart: Codable, Equatable, Sendable {
    public var text: String
    public var say: Said?
    public init(text: String, say: Said? = nil) {
        self.text = text
        self.say = say
    }
}

public struct ConfirmRequest: Codable, Equatable, Sendable {
    public var confirm_id: String
    public var cmd_id: String?
    public var summary: String
    public var countdown_s: Double
    /// The action's class (docs/architecture.md): no_effect, undoable,
    /// not_undoable or unknown. Absent from older brains.
    public var action_class: String?
    /// The exact action, what it acts on, and what it sends or types.
    public var action: String?
    public var target: String?
    public var content: String?
    /// The sentences of `action`, for another language. Nil: an older brain.
    public var parts: [SaidPart]?
    /// `action` in the picked language; the exact command in it stays as it is.
    public var shownAction: String? {
        guard !Words.isEnglish, let parts, !parts.isEmpty else { return action }
        return parts.map { p in
            let s = Words.said(p.text, p.say)
            return s.hasSuffix(".") || s.hasSuffix("।") ? String(s.dropLast()) : s
        }.joined(separator: ". ")
    }
    /// A spoken yes counts only when the brain said the class, and only for
    /// an action that is not "can't be undone": a voice can come from a video.
    public var acceptsVoice: Bool { action_class.map { ["undoable", "unknown", "no_effect"].contains($0) } ?? false }
    /// The brain says it can't be undone. A class this version doesn't know counts too.
    public var cantBeUndone: Bool { action_class.map { !["undoable", "unknown", "no_effect"].contains($0) } ?? false }
    public init(confirmID: String, cmdID: String?, summary: String, countdown: Double) {
        self.confirm_id = confirmID
        self.cmd_id = cmdID
        self.summary = summary
        self.countdown_s = countdown
    }
}

/// Background asks once per task whether the task may run in Drive. A
/// permission, not a confirmation: risky lines still get confirm.request.
public struct DriveRequest: Codable, Equatable, Sendable {
    public var request_id: String
    public var task_id: String
    /// keys or pointer today, more may come; show `summary`, not this.
    public var reason: String
    public var summary: String
    public var countdown_s: Double
    public init(requestID: String, taskID: String, reason: String, summary: String, countdown: Double) {
        self.request_id = requestID
        self.task_id = taskID
        self.reason = reason
        self.summary = summary
        self.countdown_s = countdown
    }
}

public struct DriveAnswered: Codable, Equatable, Sendable {
    public var request_id: String
    public var approved: Bool
    /// voice | text
    public var by: String
    public init(requestID: String, approved: Bool, by: String) {
        self.request_id = requestID
        self.approved = approved
        self.by = by
    }
}

public struct DriveTask: Codable, Equatable, Sendable {
    public var task_id: String
    public var request_id: String
    public var active: Bool
    public init(taskID: String, requestID: String, active: Bool) {
        self.task_id = taskID
        self.request_id = requestID
        self.active = active
    }
}

public struct InkDraw: Codable, Equatable, Sendable {
    public var shape: String  // circle | rect | arrow | line | text | clear
    public var params: JSONValue
    public var color: String?
    public var ttl_ms: Int?
    public init(shape: String, params: JSONValue, color: String? = nil, ttlMs: Int? = nil) {
        self.shape = shape
        self.params = params
        self.color = color
        self.ttl_ms = ttlMs
    }
}

public struct SayEvent: Codable, Equatable, Sendable {
    public var text: String
    /// How another language says it: only on the brain's own sentences.
    public var say: Said?
}

/// `say.partial`: the words so far of a say line the model is still writing,
/// or `withdrawn: true` when that line will not run.
public struct SayPartial: Codable, Equatable, Sendable {
    public var text: String
    public var withdrawn: Bool?
}

public struct RoutineStep: Codable, Equatable, Sendable {
    public var action: String
    public var role: String?
    public var label: String?
    public var word: Int?
}

public struct RoutinePlan: Codable, Equatable, Sendable {
    public var request: String
    public var target: String
    public var steps: [RoutineStep]
}

/// `routines.set`: replaces the named plans of this session. Starts nothing.
public struct RoutinesSet: Codable, Equatable, Sendable {
    public var routines: [NamedRoutine]
    public init(routines: [NamedRoutine]) { self.routines = routines }
}

public struct NamedRoutine: Codable, Equatable, Sendable {
    public var name: String
    public var plan: RoutinePlan

    public init(name: String, plan: RoutinePlan) {
        self.name = name
        self.plan = plan
    }
}

public struct TaskUpdated: Codable, Equatable, Sendable {
    public var routine: RoutinePlan? = nil
    public var task_id: String
    public var state: String
    public var title: String
    public var notes: [String]?
    /// "user" when the user started it (typed, spoken, re-activated); "model"
    /// for a task the model added. Memory keeps only "user" tasks.
    public var origin: String?
    /// How a finished task ended: "completed", "needs_input" (on a question,
    /// its last note) or "stopped". Nil from an older brain.
    public var outcome: String?
    public init(taskID: String, state: String, title: String, notes: [String]? = nil, origin: String? = nil) {
        self.task_id = taskID
        self.state = state
        self.title = title
        self.notes = notes
        self.origin = origin
    }

    public var startedByUser: Bool { origin == "user" }
    public var needsAnswer: Bool { state == "done" && outcome == "needs_input" }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        // Task ids may arrive as numbers (the Python task store uses ints).
        if let s = try? c.decode(String.self, forKey: .task_id) {
            task_id = s
        } else {
            task_id = String(try c.decode(Int.self, forKey: .task_id))
        }
        state = try c.decode(String.self, forKey: .state)
        title = (try? c.decode(String.self, forKey: .title)) ?? ""
        if let list = try? c.decode([String].self, forKey: .notes) {
            notes = list
        } else if let one = try? c.decode(String.self, forKey: .notes) {
            notes = [one]
        } else {
            notes = nil
        }
        origin = try? c.decode(String.self, forKey: .origin)
        outcome = try? c.decode(String.self, forKey: .outcome)
        routine = try? c.decode(RoutinePlan.self, forKey: .routine)
    }
}

public struct ClockReport: Codable, Equatable, Sendable {
    public var cmd_id: String
    public var obs: Double?
    public var net: Double?
    public var inf: Double?
    public var line: Double?
    public var disp: Double?
    public var app: Double?
    public var fb: Double?
}

/// `model.call`: one model request is over, for the activity log (only with
/// the `activity.log` capability). Counts and names only. `usd` nil: the
/// price is unknown, never guessed; `billing` says why.
public struct ModelCall: Codable, Equatable, Sendable {
    public var task_id: String?
    public var source: String
    public var provider: String
    public var model: String
    public var turn: Int?
    public var images: Int
    public var input_tokens: Int?
    public var output_tokens: Int?
    public var usd: Double?
    public var billing: String
    public var cmd_ids: [String]
}

public struct ErrorEvent: Codable, Equatable, Sendable {
    public var code: String
    public var message: String
    /// Push to talk only: the brain could not transcribe the recording, so the
    /// app may transcribe its own copy on device (docs/PROTOCOL.md).
    public var speech_fallback: Bool?

    public init(code: String, message: String, speech_fallback: Bool? = nil) {
        self.code = code
        self.message = message
        self.speech_fallback = speech_fallback
    }
}

// MARK: - Undo (docs/architecture.md, "New messages")

/// Before a changing action: read the old value. Changes nothing.
public struct UndoPrepare: Codable, Equatable, Sendable {
    public var id: String
    /// The same object as in the action message.
    public var cmd: WireCommand
    public init(id: String, cmd: WireCommand) { self.id = id; self.cmd = cmd }
}

/// Which control (or app) a change was made to. Restoring needs every part to match.
public struct UndoTarget: Codable, Equatable, Sendable {
    public var app: String
    public var bundle: String
    public var pid: Int?
    /// Process start time, seconds since 1970.
    public var started: Double?
    public var window: String
    public var role: String
    public var label: String
    public var identifier: String
    /// Position in the control tree: child numbers from the window down, "0.2.1".
    public var path: String

    public init(app: String, bundle: String, pid: Int?, started: Double?, window: String = "", role: String, label: String = "",
                identifier: String = "", path: String = "") {
        self.app = app
        self.bundle = bundle
        self.pid = pid
        self.started = started
        self.window = window
        self.role = role
        self.label = label
        self.identifier = identifier
        self.path = path
    }
}

/// What the app read about the target. Feeds the brain's fixed classes.
public struct UndoFacts: Codable, Equatable, Sendable {
    public var role: String
    public var label: String
    public var password: Bool
    public var rich: Bool
    public var search: Bool
    public var editor: Bool
    /// For `open`: the app was running already. Null when unknown.
    public var was_running: Bool?

    public init(role: String, label: String = "", password: Bool = false, rich: Bool = false, search: Bool = false, editor: Bool = false,
                wasRunning: Bool? = nil) {
        self.role = role
        self.label = label
        self.password = password
        self.rich = rich
        self.search = search
        self.editor = editor
        was_running = wasRunning
    }
}

public struct UndoPrepared: Codable, Equatable, Sendable {
    public var id: String
    public var restorable: Bool
    /// Why not, one word; null when it is.
    public var reason: String?
    public var before: JSONValue?
    public var target: UndoTarget?
    public var facts: UndoFacts?

    public init(id: String, restorable: Bool, reason: String? = nil, before: JSONValue? = nil, target: UndoTarget? = nil,
                facts: UndoFacts? = nil) {
        self.id = id
        self.restorable = restorable
        self.reason = reason
        self.before = before
        self.target = target
        self.facts = facts
    }
}

/// `undo` in a command result.
public struct UndoOutcome: Codable, Equatable, Sendable {
    public var id: String
    public var after: JSONValue?
    /// done, failed (nothing changed) or unknown.
    public var outcome: String
    /// For an app the line opened: its target again, now with the process
    /// number and start time, so undo knows this copy after a restart.
    public var target: UndoTarget?

    public init(id: String, after: JSONValue? = nil, outcome: String, target: UndoTarget? = nil) {
        self.id = id
        self.after = after
        self.outcome = outcome
        self.target = target
    }
}

public struct UndoRestore: Codable, Equatable, Sendable {
    public var id: String
    public var target: UndoTarget
    /// text, toggle, choice or app
    public var kind: String
    public var expect: JSONValue?
    public var value: JSONValue?

    public init(id: String, target: UndoTarget, kind: String, expect: JSONValue, value: JSONValue) {
        self.id = id
        self.target = target
        self.kind = kind
        self.expect = expect
        self.value = value
    }
}

public struct UndoRestored: Codable, Equatable, Sendable {
    public var id: String
    /// undone, conflict, gone or failed
    public var outcome: String
    public var now: JSONValue?

    public init(id: String, outcome: String, now: JSONValue? = nil) { self.id = id; self.outcome = outcome; self.now = now }
}

/// Read the words in a frame that was sent (ScreenTextReader).
public struct ScreenTextGet: Codable, Equatable, Sendable {
    public var id: String
    public var frame_seq: UInt32
    public init(id: String, frameSeq: UInt32) { self.id = id; frame_seq = frameSeq }
}

public struct ScreenTextLine: Codable, Equatable, Sendable {
    public var text: String
    public var x: Int
    public var y: Int
    public var w: Int
    public var h: Int
    public init(text: String, x: Int, y: Int, w: Int, h: Int) { self.text = text; self.x = x; self.y = y; self.w = w; self.h = h }
}

public struct ScreenText: Codable, Equatable, Sendable {
    public var id: String
    public var lines: [ScreenTextLine]
    public init(id: String, lines: [ScreenTextLine]) { self.id = id; self.lines = lines }
}

/// Give the system a reminder, or take it back (`do`: set or cancel).
public struct ReminderAsk: Codable, Equatable, Sendable {
    public var id: String
    public var `do`: String
    public var reminder: String
    /// Only for set: seconds since 1970, and the user's words ("" for a timer).
    public var at: Double?
    public var text: String?

    public init(id: String, do what: String, reminder: String, at: Double? = nil, text: String? = nil) {
        self.id = id
        self.do = what
        self.reminder = reminder
        self.at = at
        self.text = text
    }
}

public struct ReminderAnswer: Codable, Equatable, Sendable {
    public var id: String
    /// set, cancelled, gone, refused or failed
    public var outcome: String
    public init(id: String, outcome: String) { self.id = id; self.outcome = outcome }
}

public struct UndoRequest: Codable, Equatable, Sendable {
    /// last or task
    public var scope: String
    public var task: String?
    /// Ask first when the change is more than an hour old (the undo shortcut).
    public var ask_old: Bool?

    public init(scope: String, task: String? = nil, askOld: Bool = false) {
        self.scope = scope
        self.task = task
        ask_old = askOld ? true : nil
    }
}

public struct UndoReportRow: Codable, Equatable, Sendable {
    public var action: String
    public var kind: String
    /// undone, conflict, not_possible or unknown
    public var outcome: String
    public var reason: String?
    public var say: Said?
    /// What Open PA left there, and what is there now.
    public var ours: JSONValue?
    public var now: JSONValue?

    public init(action: String, kind: String, outcome: String, reason: String? = nil, ours: JSONValue? = nil, now: JSONValue? = nil) {
        self.action = action
        self.kind = kind
        self.outcome = outcome
        self.reason = reason
        self.ours = ours
        self.now = now
    }
}

public struct UndoReport: Codable, Equatable, Sendable {
    public var task: String
    public var undone: Int
    public var stopped: Bool
    public var rows: [UndoReportRow]

    public init(task: String, undone: Int, stopped: Bool, rows: [UndoReportRow]) {
        self.task = task
        self.undone = undone
        self.stopped = stopped
        self.rows = rows
    }
}

public struct ReceiptLine: Codable, Equatable, Sendable {
    public var text: String
    /// done, undone, not done or unclear
    public var state: String
    public var can_undo: Bool
    public var approved: Bool
    public var say: Said?
    /// The text in the picked language.
    public var shown: String { Words.said(text, say) }

    public init(text: String, state: String, canUndo: Bool, approved: Bool = false) {
        self.text = text
        self.state = state
        can_undo = canUndo
        self.approved = approved
    }
}

/// How many of each kind of thing left the computer.
public typealias SentCounts = [String: Int]

public struct Receipt: Codable, Equatable, Sendable {
    public var task: String
    public var request: String
    public var outcome: String
    public var provider: String
    /// The AI ran on this computer, or none was used.
    public var local: Bool
    /// What left the computer, by kind. Null: not counted (the task was cut off).
    public var sent: SentCounts?
    public var started: Double
    public var lines: [ReceiptLine]
    public var can_undo: Int
    /// The receipt as a text to save. Nil: an older brain.
    public var file: ReceiptFile?
    /// Nil: nothing went to an AI service, nobody counted, or an older brain.
    public var cost: ReceiptCost?
    /// Only for a cut-off task: the user may start it again (`task.again`).
    public var again: Bool?
    /// With `again`: where the task ran.
    public var again_in: AgainIn?

    public struct AgainIn: Codable, Equatable, Sendable {
        public var mode: String
        public var app: String
    }

    public init(task: String, request: String, outcome: String, provider: String, local: Bool, sent: [String: Int]?, started: Double,
                lines: [ReceiptLine], file: ReceiptFile? = nil, again: Bool? = nil, cost: ReceiptCost? = nil) {
        self.task = task
        self.request = request
        self.outcome = outcome
        self.provider = provider
        self.local = local
        self.sent = sent
        self.started = started
        self.lines = lines
        can_undo = lines.filter(\.can_undo).count
        self.file = file
        self.again = again
        self.cost = cost
    }
}

/// What a task cost, only as its AI services said it. Nothing is estimated.
public struct ReceiptCost: Codable, Equatable, Sendable {
    /// Dollars, for the `reported` requests.
    public var usd: Double
    public var reported: Int
    /// Requests that count toward a plan.
    public var plan: Int
    /// Requests with no price named.
    public var unknown: Int

    public init(usd: Double, reported: Int, plan: Int, unknown: Int) {
        self.usd = usd
        self.reported = reported
        self.plan = plan
        self.unknown = unknown
    }
}

/// A receipt as plain text, keys hidden once more. `holds`: "text" (the user's
/// words, names on the screen), "files" (names of files).
public struct ReceiptFile: Codable, Equatable, Sendable {
    public var name: String
    public var text: String
    public var holds: [String]

    public init(name: String, text: String, holds: [String]) {
        self.name = name
        self.text = text
        self.holds = holds
    }
}

public struct ReceiptShow: Codable, Equatable, Sendable {
    public var receipt: Receipt

    public init(_ receipt: Receipt) { self.receipt = receipt }
}

/// `screen.lock`.
public struct ScreenLock: Codable, Equatable, Sendable {
    public var locked: Bool

    public init(_ locked: Bool) { self.locked = locked }
}

/// `task.hold`: whether a task waits because the screen was locked.
public struct TaskHold: Codable, Equatable, Sendable {
    public enum State: String, Codable, Sendable { case locked, paused, none }
    public var state: State
}

/// `receipt.get`, `undo.keep` and `task.again`.
public struct UndoTaskRef: Codable, Equatable, Sendable {
    public var task: String

    public init(_ task: String) { self.task = task }
}

/// Tasks cut off by a crash or a quit, as they really stand.
public struct UndoRecover: Codable, Equatable, Sendable {
    public var tasks: [Receipt]

    public init(_ tasks: [Receipt]) { self.tasks = tasks }
}

public enum OpenPA {
    public static let version = "0.3.1"
    public static let clientName = "OpenPA.app/0.3"
    /// Value put in kCGEventSourceUserData on every event Open PA posts, so the
    /// listen-only tap can tell agent input from user input. Same as the Python core.
    public static let eventTag: Int64 = 0x05C7_D1FE
    public static let defaultBrainURL = "ws://127.0.0.1:8765/v1/session"
    /// Live's own voice is off: it is the hosted model's audio, and the app
    /// speaks with this Mac's voices only (`SystemSpeech`). Live answers in text.
    public static let liveVoiceOutput = false
    /// `focus.bundle`: every `ax_focus` names the app it was read in.
    /// `undo`: the old value is read before a change and can be put back.
    public static let capabilities = ["ax.query", "ax.elements", "ax.front", "live", "focus.bundle", "undo", "providers", "task.outcome", "screen.text"] + (liveVoiceOutput ? ["voice.out"] : [])
    /// "What can I say?": only phrases that were measured (benchmarks/speech/README.md,
    /// SHOWN in more_sets.py). They need no model or key. The Windows app has the same.
    public static let sayExamples = [
        (say: "Scroll down", does: "Moves the page"),
        (say: "Open calculator", does: "Opens an app by its name"),
        (say: "Take a screenshot", does: "Saves a picture of your screen"),
        (say: "Turn the volume down", does: "Changes the sound"),
        (say: "Type sounds good", does: "Types those words at your cursor"),
        (say: "Roll back the last task", does: "Asks, then undoes what it can"),
    ]
}
