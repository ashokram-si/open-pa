//! Client <-> brain wire contract, v1, shared by the Rust clients and the
//! Rust brain. The source of truth is `protocol/openpa-protocol.v1.json`;
//! `clients/core/tests/spec.rs` checks the client side of this file against
//! it and `clients/protocol/tests/spec.rs` the brain side ([`brain`]).
//!
//! The client payload types below are what the Windows and Linux clients
//! send (a subset of each schema). [`brain`] holds what the brain receives:
//! every field of every client-to-brain payload.

pub mod brain;
pub mod providers;
pub mod undo;

use serde::{Deserialize, Serialize};
use serde_json::Value;

pub const SESSION_PATH: &str = "/v1/session";
pub const DEFAULT_BRAIN_URL: &str = "ws://127.0.0.1:8765/v1/session";

pub mod ev {
    // client -> brain
    pub const SESSION_CREATE: &str = "session.create";
    pub const INPUT_TEXT_APPEND: &str = "input.text.append";
    pub const INPUT_AUDIO_END: &str = "input.audio.end";
    pub const COMMAND_RESULTS: &str = "computer.command.results";
    pub const INPUT_NACK: &str = "computer.input.nack";
    pub const TASK_ACTIVATE: &str = "task.activate";
    pub const TASK_DISMISS: &str = "task.dismiss";
    pub const TASK_FINISH: &str = "task.finish";
    pub const CONFIRM_REPLY: &str = "confirm.reply";
    /// The answer to drive.request. This client sends no drive.ask capability, so never gets one.
    pub const DRIVE_REPLY: &str = "drive.reply";
    pub const CLIENT_STATE: &str = "client.state";
    pub const FRAME_META: &str = "media.frame.meta";
    pub const LIVE_START: &str = "live.start";
    pub const LIVE_STOP: &str = "live.stop";
    pub const AX_RESULT: &str = "ax.result";
    pub const AX_ELEMENTS: &str = "ax.elements";
    /// macOS app companion events; this skeleton does not send them yet.
    pub const MEMORY_SET: &str = "memory.set";
    pub const ROUTINES_SET: &str = "routines.set";
    pub const ANSWER_INSERT: &str = "answer.insert";
    /// TODO(draw): drawing feedback (docs/draw.md); sent only by clients with
    /// the `draw` capability, which this client does not have yet.
    pub const DRAW_EVENT: &str = "draw.event";
    /// The AI settings screen (protocol/README.md, "AI providers"), on
    /// the settings connection.
    pub const PROVIDERS_LIST: &str = "providers.list";
    pub const PROVIDERS_SET: &str = "providers.set";
    pub const PROVIDERS_CONSENT: &str = "providers.consent";
    pub const PROVIDERS_CHECK: &str = "providers.check";
    pub const OLLAMA_PULL: &str = "ollama.pull";
    pub const OLLAMA_CANCEL: &str = "ollama.cancel";
    /// Undo and receipts ([`crate::undo`]): only with the `undo` capability.
    pub const UNDO_PREPARED: &str = "undo.prepared";
    pub const UNDO_RESTORED: &str = "undo.restored";
    pub const REMINDER_ANSWER: &str = "reminder.answer";
    pub const SCREEN_TEXT: &str = "screen.text";
    pub const UNDO_REQUEST: &str = "undo.request";
    pub const UNDO_KEEP: &str = "undo.keep";
    pub const TASK_AGAIN: &str = "task.again";
    pub const RECEIPT_GET: &str = "receipt.get";
    pub const UNDO_PREVIEW: &str = "undo.preview";
    pub const DEMO_START: &str = "demo.start";
    // brain -> client
    pub const SESSION_CREATED: &str = "session.created";
    pub const LABEL_UPDATED: &str = "computer.label.updated";
    pub const COMMANDS: &str = "computer.commands";
    pub const SAFETY_STARTED: &str = "computer.safety.started";
    pub const SAFETY_FINISHED: &str = "computer.safety.finished";
    pub const CONFIRM_REQUEST: &str = "confirm.request";
    /// Drive for one task (docs/PROTOCOL.md): sent only to clients with the
    /// drive.ask capability, so this client ignores them.
    pub const DRIVE_REQUEST: &str = "drive.request";
    pub const DRIVE_ANSWERED: &str = "drive.answered";
    pub const DRIVE_TASK: &str = "drive.task";
    pub const INK_DRAW: &str = "ink.draw";
    pub const SAY: &str = "say";
    /// The words so far of a say line still streaming: display only, and
    /// sent only to clients with the `say.stream` capability, so this client
    /// ignores it (the `say` that follows carries the whole line).
    pub const SAY_PARTIAL: &str = "say.partial";
    pub const TASK_UPDATED: &str = "task.updated";
    pub const CLOCK_REPORT: &str = "clock.report";
    /// One model request is over (activity log). Sent only to clients with
    /// the `activity.log` capability, so this client ignores it.
    pub const MODEL_CALL: &str = "model.call";
    pub const ERROR: &str = "error";
    pub const LIVE_STATE: &str = "live.state";
    pub const LIVE_TRANSCRIPT: &str = "live.transcript";
    pub const LIVE_ACTIVITY: &str = "live.activity";
    pub const AX_QUERY: &str = "ax.query";
    pub const PROVIDERS_STATE: &str = "providers.state";
    pub const PROVIDERS_CHECKED: &str = "providers.checked";
    pub const PROVIDERS_NOTICE: &str = "providers.notice";
    pub const OLLAMA_PROGRESS: &str = "ollama.progress";
    pub const UNDO_PREPARE: &str = "undo.prepare";
    pub const UNDO_RESTORE: &str = "undo.restore";
    pub const REMINDER_ASK: &str = "reminder.ask";
    pub const SCREEN_TEXT_GET: &str = "screen.text.get";
    pub const UNDO_REPORT: &str = "undo.report";
    pub const UNDO_RECOVER: &str = "undo.recover";
    pub const TASK_HOLD: &str = "task.hold";
    pub const SCREEN_LOCK: &str = "screen.lock";
    pub const TASK_CONTINUE: &str = "task.continue";
    pub const RECEIPT_SHOW: &str = "receipt.show";
    /// What push to talk heard, and whether it runs. Sent only to clients
    /// with the `speech.heard` capability.
    pub const SPEECH_HEARD: &str = "speech.heard";
}

pub const CLIENT_TO_BRAIN: [&str; 38] = [
    ev::SESSION_CREATE,
    ev::INPUT_TEXT_APPEND,
    ev::INPUT_AUDIO_END,
    ev::COMMAND_RESULTS,
    ev::INPUT_NACK,
    ev::TASK_ACTIVATE,
    ev::TASK_DISMISS,
    ev::TASK_FINISH,
    ev::CONFIRM_REPLY,
    ev::DRIVE_REPLY,
    ev::CLIENT_STATE,
    ev::FRAME_META,
    ev::LIVE_START,
    ev::LIVE_STOP,
    ev::AX_RESULT,
    ev::AX_ELEMENTS,
    ev::MEMORY_SET,
    ev::ROUTINES_SET,
    ev::ANSWER_INSERT,
    ev::DRAW_EVENT,
    ev::PROVIDERS_LIST,
    ev::PROVIDERS_SET,
    ev::PROVIDERS_CONSENT,
    ev::PROVIDERS_CHECK,
    ev::OLLAMA_PULL,
    ev::OLLAMA_CANCEL,
    ev::UNDO_PREPARED,
    ev::UNDO_RESTORED,
    ev::REMINDER_ANSWER,
    ev::SCREEN_TEXT,
    ev::UNDO_REQUEST,
    ev::UNDO_KEEP,
    ev::TASK_AGAIN,
    ev::RECEIPT_GET,
    ev::UNDO_PREVIEW,
    ev::DEMO_START,
    ev::SCREEN_LOCK,
    ev::TASK_CONTINUE,
];
pub const BRAIN_TO_CLIENT: [&str; 33] = [
    ev::SESSION_CREATED,
    ev::LABEL_UPDATED,
    ev::COMMANDS,
    ev::SAFETY_STARTED,
    ev::SAFETY_FINISHED,
    ev::CONFIRM_REQUEST,
    ev::DRIVE_REQUEST,
    ev::DRIVE_ANSWERED,
    ev::DRIVE_TASK,
    ev::INK_DRAW,
    ev::SAY,
    ev::SAY_PARTIAL,
    ev::TASK_UPDATED,
    ev::CLOCK_REPORT,
    ev::MODEL_CALL,
    ev::ERROR,
    ev::LIVE_STATE,
    ev::LIVE_TRANSCRIPT,
    ev::LIVE_ACTIVITY,
    ev::AX_QUERY,
    ev::PROVIDERS_STATE,
    ev::PROVIDERS_CHECKED,
    ev::PROVIDERS_NOTICE,
    ev::OLLAMA_PROGRESS,
    ev::UNDO_PREPARE,
    ev::UNDO_RESTORE,
    ev::REMINDER_ASK,
    ev::SCREEN_TEXT_GET,
    ev::UNDO_REPORT,
    ev::UNDO_RECOVER,
    ev::RECEIPT_SHOW,
    ev::SPEECH_HEARD,
    ev::TASK_HOLD,
];

/// Capabilities this skeleton implements. `live` and `voice.out` come later.
pub const CAPABILITIES: [&str; 2] = ["ax.query", "ax.elements"];
/// Sent on top by a client that can read old values and put them back, and
/// that can show the receipt. No client here sends it yet.
pub const UNDO_CAPABILITY: &str = "undo";
/// Sent on top by a client that shows a task ended on a question as such.
pub const OUTCOME_CAPABILITY: &str = "task.outcome";

#[derive(Serialize, Deserialize, Debug, Clone, Copy, PartialEq, Eq, Default)]
#[serde(rename_all = "kebab-case")]
pub enum Mode {
    /// Plan every event, post nothing. The default.
    #[default]
    DryRun,
    /// Act on the bound target app only, without the user's pointer.
    Background,
    /// Post real input; needs explicit drive consent.
    Drive,
    /// Explain, point and draw; never act. The client refuses every
    /// input-posting command itself, whatever the brain sends.
    Guide,
}

impl Mode {
    pub fn as_str(self) -> &'static str {
        match self {
            Mode::DryRun => "dry-run",
            Mode::Background => "background",
            Mode::Drive => "drive",
            Mode::Guide => "guide",
        }
    }
    pub fn parse(s: &str) -> Option<Mode> {
        match s {
            "dry-run" => Some(Mode::DryRun),
            "background" => Some(Mode::Background),
            "drive" => Some(Mode::Drive),
            "guide" => Some(Mode::Guide),
            _ => None,
        }
    }
    /// Modes where nothing is ever posted to an app.
    pub fn posts_nothing(self) -> bool {
        matches!(self, Mode::DryRun | Mode::Guide)
    }
}

/// `platform` in session.create: which keyboard the planner writes for
/// (ctrl shortcuts on Windows and Linux, cmd on macOS).
pub const PLATFORMS: [&str; 3] = ["macos", "windows", "linux"];

/// The platform a client binary declares, from its name: "openpa-windows/…"
/// is windows, "openpa-linux/…" linux. Other names (tests) declare none and
/// the brain assumes macOS.
pub fn platform_of(client_name: &str) -> Option<&'static str> {
    let base = client_name.split('/').next().unwrap_or_default();
    match base {
        "openpa-windows" => Some("windows"),
        "openpa-linux" => Some("linux"),
        _ => None,
    }
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct Envelope {
    #[serde(rename = "type")]
    pub kind: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub id: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub session: Option<String>,
    #[serde(default)]
    pub ts: f64,
    pub data: Value,
}

// ------------------------------------------------------------------ client -> brain

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct DisplayInfo {
    pub id: u32,
    pub width_pt: f64,
    pub height_pt: f64,
    pub scale: f64,
    pub origin: [f64; 2],
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct SessionCreate {
    pub client: String,
    pub displays: Vec<DisplayInfo>,
    pub modes: Vec<Mode>,
    pub mode: Mode,
    pub input_backend: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub target_app: Option<String>,
    pub capabilities: Vec<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub drive_consent: Option<bool>,
    /// macos, windows or linux; absent: the brain assumes its own OS.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub platform: Option<String>,
    /// The owner proof of a client whose launcher started the brain: a
    /// fresh nonce and HMAC-SHA256(token, "openpa owner app\n" + nonce).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub owner_nonce: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub owner_proof: Option<String>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct FrameMeta {
    pub seq: u32,
    pub width: u32,
    pub height: u32,
    pub display: u32,
    pub scale: f64,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub changed_rect: Option<Vec<i64>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub region: Option<[f64; 4]>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub windows: Option<u32>,
    /// When the pixels were captured (session clock, never after the frame's
    /// ts). The brain counts a frame captured after a command's `at` as
    /// showing it, even when the frame arrives before the acknowledgement.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub captured: Option<f64>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct CommandResult {
    pub cmd_id: String,
    pub ok: bool,
    pub at: f64,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub error: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub observed: Option<Value>,
    /// What the line changed, for a line that came with a `journal_id`.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub undo: Option<undo::UndoOutcome>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct CommandResults {
    pub results: Vec<CommandResult>,
}

#[derive(Serialize, Deserialize, Debug, Clone, Copy, PartialEq, Eq)]
#[serde(rename_all = "kebab-case")]
pub enum NackScope {
    UserInput,
    Escape,
    Permission,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct InputNack {
    pub scope: NackScope,
    pub cmd_ids: Vec<String>,
    pub released: Vec<String>,
}

/// In `session.create.capabilities`: this client shows what push to talk heard.
pub const HEARD_CAPABILITY: &str = ev::SPEECH_HEARD;
/// This client shows `providers.notice`.
pub const PROVIDERS_CAPABILITY: &str = "providers";

/// What push to talk heard.
#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct SpeechHeard {
    pub text: String,
    pub status: HeardStatus,
    /// With `Unsure`: the recognizer's own words, when `text` is what they
    /// probably meant. The app asks, without taking the keyboard.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub heard: Option<String>,
}

impl SpeechHeard {
    /// Words that only sound like an undo or a cancel: a quiet question. Any
    /// other command they were probably meant to be waits in the box.
    pub fn asks_quietly(&self) -> bool {
        self.heard.is_some() && (self.text.starts_with("undo") || self.text.starts_with("cancel"))
    }
}

/// `Run`: the request starts. `Cut` and `Unsure`: nothing runs until the user
/// edits or confirms the words.
#[derive(Serialize, Deserialize, Debug, Clone, Copy, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum HeardStatus {
    Run,
    Cut,
    Unsure,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct ConfirmReply {
    pub confirm_id: String,
    pub approved: bool,
    /// How the user said yes. Missing counts as a voice, which is not enough
    /// for an action that can't be undone.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub by: Option<undo::By>,
}

#[derive(Serialize, Deserialize, Debug, Clone, Copy, PartialEq)]
pub struct Point {
    pub x: f64,
    pub y: f64,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct ClientState {
    pub held: Vec<String>,
    /// The target's name when it is frontmost, else null: never another app's name.
    pub frontmost_app: Option<String>,
    pub pointer: Point,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub drive_consent: Option<bool>,
    /// The bound target's focused element: role, name and `after_cmd`, never
    /// a value, never another app's. Absent: nothing focused, or unknown.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub ax_focus: Option<brain::AxFocus>,
    /// Why no picture is sent now. The last one is not the current screen.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub frames_held: Option<String>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq, Default)]
pub struct AxElement {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub n: Option<u32>,
    pub role: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub title: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub label: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub placeholder: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub id: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub value: Option<String>,
    /// `Some(false)` for a disabled element; omitted when enabled.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub enabled: Option<bool>,
    /// Title and text of the dialog, sheet or alert the element sits in
    /// (`Delete "Report 12"? This cannot be undone.`), for the brain's
    /// safety gate; omitted outside a dialog.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub dialog: Option<String>,
    pub x: i64,
    pub y: i64,
    pub w: i64,
    pub h: i64,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct AxElements {
    pub table: String,
    pub frame_seq: u32,
    pub frame: [u32; 2],
    #[serde(skip_serializing_if = "Option::is_none")]
    pub elements: Option<Vec<AxElement>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub truncated: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub unchanged: Option<bool>,
    /// Elements out of view, unnumbered: for the brain's safety gate only
    /// (`privacy::gate_table`), never a target. Sent with `elements`.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub offscreen: Option<Vec<AxElement>>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct AxResult {
    pub query_id: String,
    pub app: Option<String>,
    pub elements: Vec<AxElement>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub frame: Option<[u32; 2]>,
}

// ------------------------------------------------------------------ brain -> client

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct SessionCreated {
    pub session: String,
    pub brain: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub missing_key_env: Option<String>,
    #[serde(default)]
    pub provider: Option<String>,
    #[serde(default)]
    pub decider: Option<String>,
    /// The brain's speech-to-text spec. Absent from older brains.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub stt: Option<String>,
    /// Speech-to-text runs on this computer. Absent from older brains.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub voice_local: Option<bool>,
    /// The planner and the safety check run on the brain's computer. Absent
    /// from older brains.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub screen_local: Option<bool>,
    /// The brain's answer to the owner proof: HMAC-SHA256(token,
    /// "openpa owner brain\n" + nonce). Absent when no proof was asked or
    /// the brain holds no token.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub owner_proof: Option<String>,
    /// The brain keeps a journal for this session: undo and receipts work.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub undo: Option<bool>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct LabelUpdated {
    pub label: String,
    #[serde(default)]
    pub detail: Option<String>,
}

#[derive(Serialize, Deserialize, Debug, Clone, Copy, PartialEq)]
pub struct Target {
    pub x: f64,
    pub y: f64,
    #[serde(default)]
    pub display: Option<u32>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct ElementRef {
    pub table: String,
    pub n: u32,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct WireCommand {
    pub cmd_id: String,
    pub line: String,
    #[serde(default)]
    pub seq: Option<u32>,
    #[serde(default)]
    pub frame_seq: Option<u32>,
    #[serde(default)]
    pub mode: Option<Mode>,
    #[serde(default)]
    pub target: Option<Target>,
    #[serde(default)]
    pub element: Option<ElementRef>,
    /// The user said yes to this line (the brain asked first). The client
    /// types into a password field only with it (`secure_field` otherwise).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub confirmed: Option<bool>,
    /// Background `open` of an app or folder only: bring it forward (the one
    /// line of an open-only task). Clients that cannot activate ignore it.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub activate: Option<bool>,
    /// The journal row of this line: its result then carries `undo`.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub journal_id: Option<String>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct Commands {
    pub cmds: Vec<WireCommand>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub frame_seq: Option<u32>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct ConfirmRequest {
    pub confirm_id: String,
    #[serde(default)]
    pub cmd_id: Option<String>,
    #[serde(deserialize_with = "undo::line")]
    pub summary: String,
    pub countdown_s: f64,
    /// The exact action (undo sessions): show these four as they are. Only
    /// `content`, the text to type, keeps its line breaks.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub action_class: Option<undo::ActionClass>,
    #[serde(
        default,
        skip_serializing_if = "Option::is_none",
        deserialize_with = "undo::some_line"
    )]
    pub action: Option<String>,
    #[serde(
        default,
        deserialize_with = "undo::some_line",
        skip_serializing_if = "Option::is_none"
    )]
    pub target: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub content: Option<String>,
    /// The sentences of `action`, for a client in another language.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub parts: Vec<undo::SaidPart>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct Say {
    pub text: String,
    /// How another language says it: only on the brain's own sentences.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub say: Option<undo::Said>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct ErrorEvent {
    pub code: String,
    pub message: String,
    /// Push to talk only: the brain could not transcribe the recording, so a
    /// client may transcribe its own copy on device (the Mac app does).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub speech_fallback: Option<bool>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct AxQuery {
    pub query_id: String,
    #[serde(default)]
    pub app: Option<String>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct TaskUpdated {
    pub task_id: Value,
    pub state: String,
    pub title: String,
    #[serde(default)]
    pub notes: Vec<String>,
    /// "user", or "model" for a task the planner added.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub origin: Option<String>,
    /// How a finished task ended ("needs_input": on a question to the user),
    /// for a client that sends `OUTCOME_CAPABILITY`.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub outcome: Option<String>,
}

/// `screen.lock`: the screen was locked or another user took over, or the
/// user is back.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScreenLock {
    pub locked: bool,
}

/// `task.hold`: whether a task waits because the screen was locked.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TaskHold {
    pub state: HoldState,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum HoldState {
    Locked,
    Paused,
    None,
}

/// A decoded brain event. Events this skeleton does not act on stay `Other`.
#[derive(Debug, Clone, PartialEq)]
pub enum BrainEvent {
    SessionCreated(SessionCreated),
    Label(LabelUpdated),
    Commands(Commands),
    ConfirmRequest(ConfirmRequest),
    Say(Say),
    Error(ErrorEvent),
    AxQuery(AxQuery),
    TaskUpdated(TaskUpdated),
    UndoPrepare(undo::UndoPrepare),
    UndoRestore(undo::UndoRestore),
    UndoReport(undo::UndoReport),
    UndoRecover(undo::UndoRecover),
    Receipt(undo::ReceiptShow),
    TaskHold(TaskHold),
    Heard(SpeechHeard),
    Providers(providers::ProvidersState),
    ProvidersChecked(providers::ProvidersChecked),
    ProvidersNotice(providers::ProvidersNotice),
    OllamaProgress(providers::OllamaProgress),
    Other(String),
}

impl BrainEvent {
    pub fn parse(text: &str) -> Result<BrainEvent, String> {
        let env: Envelope = serde_json::from_str(text).map_err(|e| format!("bad envelope: {e}"))?;
        // serde also reads a struct from an array: `["Working"]` as a label.
        if !env.data.is_object() && BRAIN_TO_CLIENT.contains(&env.kind.as_str()) {
            return Err(format!("bad {} data: expected an object", env.kind));
        }
        fn data<T: serde::de::DeserializeOwned>(env: &Envelope) -> Result<T, String> {
            serde_json::from_value(env.data.clone()).map_err(|e| format!("bad {} data: {e}", env.kind))
        }
        Ok(match env.kind.as_str() {
            ev::SESSION_CREATED => BrainEvent::SessionCreated(data(&env)?),
            ev::LABEL_UPDATED => BrainEvent::Label(data(&env)?),
            ev::COMMANDS => {
                let mut batch: Commands = data(&env)?;
                // As on Swift, the batch supplies only missing frame references.
                // The session still handles legacy seq and validates the mapping.
                if let Some(seq) = batch.frame_seq {
                    for cmd in &mut batch.cmds {
                        cmd.frame_seq.get_or_insert(seq);
                    }
                }
                BrainEvent::Commands(batch)
            }
            ev::CONFIRM_REQUEST => BrainEvent::ConfirmRequest(data(&env)?),
            ev::SAY => BrainEvent::Say(data(&env)?),
            ev::ERROR => BrainEvent::Error(data(&env)?),
            ev::AX_QUERY => BrainEvent::AxQuery(data(&env)?),
            ev::TASK_UPDATED => BrainEvent::TaskUpdated(data(&env)?),
            ev::UNDO_PREPARE => BrainEvent::UndoPrepare(data(&env)?),
            ev::UNDO_RESTORE => BrainEvent::UndoRestore(data(&env)?),
            ev::UNDO_REPORT => BrainEvent::UndoReport(data(&env)?),
            ev::UNDO_RECOVER => BrainEvent::UndoRecover(data(&env)?),
            ev::RECEIPT_SHOW => BrainEvent::Receipt(data(&env)?),
            ev::TASK_HOLD => BrainEvent::TaskHold(data(&env)?),
            ev::SPEECH_HEARD => BrainEvent::Heard(data(&env)?),
            ev::PROVIDERS_STATE => BrainEvent::Providers(data(&env)?),
            ev::PROVIDERS_CHECKED => BrainEvent::ProvidersChecked(data(&env)?),
            ev::PROVIDERS_NOTICE => BrainEvent::ProvidersNotice(data(&env)?),
            ev::OLLAMA_PROGRESS => BrainEvent::OllamaProgress(data(&env)?),
            other if BRAIN_TO_CLIENT.contains(&other) => BrainEvent::Other(other.to_string()),
            other => return Err(format!("unknown event {other}")),
        })
    }
}

/// One client envelope as JSON text.
pub fn encode(kind: &str, session: Option<&str>, ts: f64, id: u64, data: &impl Serialize) -> String {
    let env = Envelope {
        kind: kind.to_string(),
        id: Some(format!("evt_{id:016x}")),
        session: session.map(str::to_string),
        ts,
        data: serde_json::to_value(data).expect("payload serializes"),
    };
    serde_json::to_string(&env).expect("envelope serializes")
}

#[cfg(test)]
mod tests {
    use super::*;

    /// freefall 3363.
    #[test]
    fn event_data_is_an_object() {
        let label = |data: &str| BrainEvent::parse(&format!(r#"{{"type":"computer.label.updated","data":{data}}}"#));
        assert!(label(r#"{"label":"Working"}"#).is_ok());
        assert!(label(r#"["Working"]"#).is_err());
        assert!(BrainEvent::parse(r#"{"type":"live.state","data":[]}"#).is_err());
        assert!(BrainEvent::parse(r#"{"type":"live.state","data":{"on":true}}"#).is_ok());
    }

    #[test]
    fn modes_use_wire_names() {
        assert_eq!(serde_json::to_string(&Mode::DryRun).unwrap(), "\"dry-run\"");
        assert_eq!(Mode::parse("drive"), Some(Mode::Drive));
        assert_eq!(Mode::default(), Mode::DryRun);
        assert_eq!(serde_json::to_string(&Mode::Guide).unwrap(), "\"guide\"");
        assert_eq!(Mode::parse("guide"), Some(Mode::Guide));
        assert!(Mode::Guide.posts_nothing() && Mode::DryRun.posts_nothing() && !Mode::Background.posts_nothing());
    }

    #[test]
    fn platform_comes_from_the_client_binary() {
        assert_eq!(platform_of("openpa-windows/0.1"), Some("windows"));
        assert_eq!(platform_of("openpa-linux/0.1"), Some("linux"));
        assert_eq!(platform_of("openpa-test/0.1"), None);
        assert_eq!(platform_of("openpa-windows-evil/0.1"), None);
        assert!(PLATFORMS.contains(&"windows"));
    }

    #[test]
    fn parses_commands_and_rejects_unknown_events() {
        let text = r#"{"type":"computer.commands","id":"e","session":"s","ts":1,
            "data":{"cmds":[{"cmd_id":"c1","line":"click 10 20","seq":3,"frame_seq":3,"mode":"dry-run",
            "target":{"x":10,"y":20,"display":1}}]}}"#;
        match BrainEvent::parse(text).unwrap() {
            BrainEvent::Commands(c) => {
                assert_eq!(c.cmds[0].mode, Some(Mode::DryRun));
                assert_eq!(c.cmds[0].target.unwrap().display, Some(1));
            }
            other => panic!("{other:?}"),
        }
        assert!(BrainEvent::parse(r#"{"type":"nope","data":{}}"#).is_err());
        assert_eq!(
            BrainEvent::parse(r#"{"type":"clock.report","data":{"cmd_id":"c"}}"#).unwrap(),
            BrainEvent::Other("clock.report".into())
        );
        for kind in [ev::DRIVE_REQUEST, ev::DRIVE_ANSWERED, ev::DRIVE_TASK] {
            let text = format!(r#"{{"type":"{kind}","data":{{}}}}"#);
            assert_eq!(BrainEvent::parse(&text).unwrap(), BrainEvent::Other(kind.into()));
        }
        // Known and ignored: a brain that sends it anyway never ends the session.
        assert_eq!(
            BrainEvent::parse(r#"{"type":"model.call","data":{"source":"planner","images":1}}"#).unwrap(),
            BrainEvent::Other("model.call".into())
        );
    }

    #[test]
    fn undo_messages_decode_and_old_ones_stay_as_they_were() {
        let parse = |kind: &str, data: Value| {
            BrainEvent::parse(&serde_json::json!({"type": kind, "data": data}).to_string()).unwrap()
        };
        let item = serde_json::json!({"cmd_id": "c_1", "line": "type \"Hi\"", "journal_id": "9f2c"});
        let BrainEvent::UndoPrepare(p) = parse(ev::UNDO_PREPARE, serde_json::json!({"id": "9f2c", "cmd": item})) else {
            panic!()
        };
        assert_eq!(p.cmd.journal_id.as_deref(), Some("9f2c"));
        let BrainEvent::ConfirmRequest(c) = parse(
            ev::CONFIRM_REQUEST,
            serde_json::json!({"confirm_id": "5", "summary": "s", "countdown_s": 60, "action_class": "not_undoable",
                "action": "press \"Send\"", "target": "Send in Mail", "content": ""}),
        ) else {
            panic!()
        };
        assert_eq!(c.action_class, Some(undo::ActionClass::NotUndoable));
        // Without undo the fields are absent, both ways.
        let old = parse(
            ev::CONFIRM_REQUEST,
            serde_json::json!({"confirm_id": "5", "summary": "s", "countdown_s": 60}),
        );
        assert!(matches!(old, BrainEvent::ConfirmRequest(c) if c.action_class.is_none() && c.content.is_none()));
        let reply = ConfirmReply {
            confirm_id: "5".into(),
            approved: true,
            by: None,
        };
        assert_eq!(
            serde_json::to_string(&reply).unwrap(),
            r#"{"confirm_id":"5","approved":true}"#
        );
        // True, false and text are different values, and null is no value to restore.
        use undo::UndoValue::{On, Text};
        let v = |t: &str| serde_json::from_str::<undo::UndoValue>(t);
        assert_eq!(
            (v("true").unwrap(), v("\"true\"").unwrap()),
            (On(true), Text("true".into()))
        );
        assert!(v("null").is_err() && v("1").is_err());
        // A task that was cut off has no count.
        let cut = serde_json::json!({"task": "3", "request": "r", "outcome": "interrupted", "provider": "none",
            "local": true, "sent": null, "started": 1.5, "can_undo": 0,
            "lines": [{"text": "t", "state": "not done", "can_undo": false, "approved": false}]});
        let BrainEvent::UndoRecover(r) = parse(ev::UNDO_RECOVER, serde_json::json!({"tasks": [cut]})) else {
            panic!()
        };
        assert_eq!(
            (r.tasks[0].sent.as_ref(), r.tasks[0].lines[0].state),
            (None, undo::LineState::NotDone)
        );
    }

    #[test]
    fn open_items_carry_activate_and_others_leave_it_out() {
        let text = r#"{"type":"computer.commands","id":"e","session":"s","ts":1,
            "data":{"cmds":[{"cmd_id":"c1","line":"open \"Calendar\"","mode":"background","activate":true},
            {"cmd_id":"c2","line":"scroll down 3","mode":"background"}]}}"#;
        match BrainEvent::parse(text).unwrap() {
            BrainEvent::Commands(c) => {
                assert_eq!(c.cmds[0].activate, Some(true));
                assert_eq!(c.cmds[1].activate, None);
                assert!(!serde_json::to_string(&c.cmds[1]).unwrap().contains("activate"));
            }
            other => panic!("{other:?}"),
        }
    }
}

#[cfg(test)]
mod heard_tests {
    use super::*;

    #[test]
    fn only_an_undo_or_a_cancel_asks_quietly() {
        let h = |text: &str, heard: Option<&str>| SpeechHeard {
            text: text.into(),
            status: HeardStatus::Unsure,
            heard: heard.map(Into::into),
        };
        assert!(h("undo that", Some("I'll do that")).asks_quietly());
        assert!(h("cancel", Some("council")).asks_quietly());
        assert!(!h("type hello world", Some("Tight hello world")).asks_quietly());
        assert!(!h("undo that", None).asks_quietly());
    }
}
