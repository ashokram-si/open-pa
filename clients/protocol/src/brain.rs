//! The brain's side of the wire: every client-to-brain payload with every
//! field of its schema, and the brain-to-client payloads the client crates
//! do not decode yet. Rust brain phase 1.
//!
//! Received payloads reject unknown fields, as the schema does
//! (`additionalProperties: false`). `clients/protocol/tests/spec.rs` decodes
//! every example of the spec through [`ClientEvent::decode`] and checks each
//! type's fields against the schema.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::undo::{By, ReminderAnswer, ScreenText, UndoOutcome, UndoPrepared, UndoRequest, UndoRestored, UndoTaskRef};
use crate::{BRAIN_TO_CLIENT, CLIENT_TO_BRAIN, Envelope, Mode, NackScope, ev};

// ------------------------------------------------------------------ client -> brain

#[derive(Serialize, Deserialize, Debug, Clone, Copy, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum Platform {
    Macos,
    Windows,
    Linux,
}

#[derive(Serialize, Deserialize, Debug, Clone, Copy, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum Capture {
    Screen,
    App,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Display {
    pub id: u32,
    pub width_pt: f64,
    pub height_pt: f64,
    pub scale: f64,
    pub origin: [f64; 2],
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct SessionCreate {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub client: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub displays: Option<Vec<Display>>,
    pub modes: Vec<Mode>,
    pub mode: Mode,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub input_backend: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub target_app: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub capabilities: Option<Vec<String>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub drive_consent: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub capture: Option<Capture>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub confirmations: Option<bool>,
    /// Absent: the brain assumes its own OS.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub platform: Option<Platform>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub app_notes: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub purpose: Option<Purpose>,
    /// The app that started the brain proves its owner token with a fresh
    /// nonce and HMAC-SHA256(token, "openpa owner app\n" + nonce); the
    /// token itself never crosses the socket.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub owner_nonce: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub owner_proof: Option<String>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct InputTextAppend {
    pub text: String,
    /// A History replay: the task starts with origin model, never remembered.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub replay: Option<bool>,
    /// The explicit Run button: the text names a routine, never a new prompt.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub routine_only: Option<bool>,
    /// The app's own transcript of a push to talk: handled as speech.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub spoken: Option<bool>,
    /// With `spoken`: how sure the recognizer was of its least sure word, 0 to 1.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub confidence: Option<f64>,
    /// With `spoken`: the voice was still at full strength at the release.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub clipped: Option<bool>,
    /// With `spoken`: what other recognizers on this computer wrote for the same recording.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub alternatives: Option<Vec<String>>,
    /// With `spoken`: the pointer in global points at the release.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub pointer: Option<Map<String, Value>>,
    /// The user edited the last heard text: the task it started is stopped first.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub corrects: Option<bool>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Empty {}

/// The talk keys came up after a recording the brain transcribes.
#[derive(Serialize, Deserialize, Debug, Clone, PartialEq, Default)]
#[serde(deny_unknown_fields)]
pub struct InputAudioEnd {
    /// The pointer in global points at the release.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub pointer: Option<Map<String, Value>>,
    /// The microphone changed or went away: the brain asks before it acts.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub clipped: Option<bool>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct CommandResult {
    pub cmd_id: String,
    pub ok: bool,
    pub at: f64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub error: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub observed: Option<Map<String, Value>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub undo: Option<UndoOutcome>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct CommandResults {
    pub results: Vec<CommandResult>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct InputNack {
    pub scope: NackScope,
    pub cmd_ids: Vec<String>,
    pub released: Vec<String>,
}

/// A task id: the brain's own integer, or a string a client echoes back.
#[derive(Serialize, Deserialize, Debug, Clone, PartialEq, Eq)]
#[serde(untagged)]
pub enum TaskId {
    Int(i64),
    Str(String),
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct TaskAction {
    pub task_id: TaskId,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct ConfirmReply {
    pub confirm_id: String,
    pub approved: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub by: Option<By>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct DriveReply {
    pub request_id: String,
    pub approved: bool,
}

#[derive(Serialize, Deserialize, Debug, Clone, Copy, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Point {
    pub x: f64,
    pub y: f64,
}

/// The focused element of the target app: what Space or Return would press.
#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct AxFocus {
    pub role: String,
    pub title: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub context: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub after_cmd: Option<String>,
    /// The bundle id of the app the focus was read in (clients with the
    /// `focus.bundle` capability, the Mac app).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub bundle: Option<String>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct ClientState {
    pub held: Vec<String>,
    /// The target's name when it is frontmost, else null.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub frontmost_app: Option<String>,
    /// The bundle id of the app `frontmost_app` names (macOS), same rule.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub frontmost_bundle: Option<String>,
    /// The bundle id of the app a key line would go to now (clients with the
    /// `focus.bundle` capability, the Mac app).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub keys_bundle: Option<String>,
    /// The last command that had finished when `frontmost_app` was read (the Mac app).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub front_after_cmd: Option<String>,
    pub pointer: Point,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub drive_consent: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub ax_focus: Option<AxFocus>,
    /// While the client holds frames (a password field it cannot hide, or
    /// no Accessibility access): the reason, and since when.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub frames_held: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub frames_held_since: Option<f64>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct FrameMeta {
    pub seq: u64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub width: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub height: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub display: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub scale: Option<f64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub changed_rect: Option<Vec<i64>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub region: Option<[f64; 4]>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub windows: Option<u32>,
    /// When the pixels were captured, on the client clock of `ts` and a
    /// command result's `at` (never later than `ts`).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub captured: Option<f64>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct LiveStart {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub provider: Option<String>,
    /// Spoken replies are opt-in: anything but true keeps the voice silent.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub speak: Option<bool>,
}

/// One row of the accessibility table. Role and names are untrusted app text.
#[derive(Serialize, Deserialize, Debug, Clone, PartialEq, Default)]
#[serde(deny_unknown_fields)]
pub struct AxElement {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub n: Option<u32>,
    pub role: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub title: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub label: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub placeholder: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub id: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub value: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub enabled: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub help: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub ancestor: Option<String>,
    /// Title and text of the dialog, sheet or alert around the element.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub dialog: Option<String>,
    /// The open menu, popover, sheet or dialog the element sits in, on top
    /// of the app ("menu", "popover", "sheet" or "dialog"); listed first.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub layer: Option<String>,
    pub x: i64,
    pub y: i64,
    pub w: i64,
    pub h: i64,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct AxElements {
    pub table: String,
    pub frame_seq: u64,
    pub frame: [u32; 2],
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub elements: Option<Vec<AxElement>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub truncated: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub unchanged: Option<bool>,
    /// Elements out of view, unnumbered: for the brain's safety gate only
    /// (`privacy::gate_table`), never a target. Sent with `elements`.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub offscreen: Option<Vec<AxElement>>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct AxResult {
    pub query_id: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub app: Option<String>,
    pub elements: Vec<AxElement>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub windows: Option<Vec<[i64; 4]>>,
    /// Every window that can put something in front of the app (its windows
    /// on every layer, alerts, system prompts); the replan check reads it.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub covers: Option<Vec<[i64; 4]>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub frame: Option<[u32; 2]>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct MemorySet {
    pub text: String,
}

#[derive(Serialize, Deserialize, Debug, Clone, Copy, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum RoutineAction {
    Press,
    Focus,
    Type,
    Plan,
}

/// One routine step. Which fields an action needs (role and label, and word
/// for type) is checked where the brain builds the routine catalog.
#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct RoutineStep {
    pub action: RoutineAction,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub role: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub label: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub word: Option<u32>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct RoutinePlan {
    pub request: String,
    pub target: String,
    pub steps: Vec<RoutineStep>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Routine {
    pub name: String,
    pub plan: RoutinePlan,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct RoutinesSet {
    pub routines: Vec<Routine>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct AnswerInsert {
    pub text: String,
}

#[derive(Serialize, Deserialize, Debug, Clone, Copy, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum DrawKind {
    Cleared,
    Dismissed,
    Moved,
    Paused,
    Resumed,
}

#[derive(Serialize, Deserialize, Debug, Clone, Copy, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum DrawBy {
    User,
    Client,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct DrawEvent {
    pub kind: DrawKind,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub ids: Option<Vec<String>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub by: Option<DrawBy>,
}

/// "purpose" of `session.create`: a connection for the AI settings only.
#[derive(Serialize, Deserialize, Debug, Clone, Copy, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum Purpose {
    Settings,
}

/// Keeps `null` (clear this setting) apart from a missing field (leave it).
fn given<'de, T: Deserialize<'de>, D: serde::Deserializer<'de>>(d: D) -> Result<Option<Option<T>>, D::Error> {
    Option::<T>::deserialize(d).map(Some)
}

/// One provider's settings, or the order. `Some(None)` clears a setting.
#[derive(Serialize, Deserialize, Debug, Clone, PartialEq, Default)]
#[serde(deny_unknown_fields)]
pub struct ProvidersSet {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub id: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub order: Option<Vec<String>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub enabled: Option<bool>,
    #[serde(default, deserialize_with = "given", skip_serializing_if = "Option::is_none")]
    pub model: Option<Option<String>>,
    #[serde(default, deserialize_with = "given", skip_serializing_if = "Option::is_none")]
    pub usd_per_day: Option<Option<f64>>,
    #[serde(default, deserialize_with = "given", skip_serializing_if = "Option::is_none")]
    pub usd_in: Option<Option<f64>>,
    #[serde(default, deserialize_with = "given", skip_serializing_if = "Option::is_none")]
    pub usd_out: Option<Option<f64>>,
    #[serde(default, deserialize_with = "given", skip_serializing_if = "Option::is_none")]
    pub base_url: Option<Option<String>>,
    #[serde(default, deserialize_with = "given", skip_serializing_if = "Option::is_none")]
    pub tier: Option<Option<String>>,
    #[serde(default, deserialize_with = "given", skip_serializing_if = "Option::is_none")]
    pub region_ok: Option<Option<bool>>,
    #[serde(default, deserialize_with = "given", skip_serializing_if = "Option::is_none")]
    pub vision: Option<Option<bool>>,
    /// May free models be asked whose company may keep and train on it?
    #[serde(default, deserialize_with = "given", skip_serializing_if = "Option::is_none")]
    pub training: Option<Option<bool>>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct ProvidersConsent {
    pub id: String,
    /// Who receives the data, exactly as the user read it.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub receiver: Option<String>,
    pub accept: bool,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct ProvidersCheck {
    pub id: String,
    /// Also send ChatGPT one short question: only on a press of Try it.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub ask: Option<bool>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct OllamaPull {
    pub model: String,
    pub agreed_gb: f64,
}

/// A decoded client event, as the brain receives it.
#[derive(Debug, Clone, PartialEq)]
pub enum ClientEvent {
    SessionCreate(SessionCreate),
    InputTextAppend(InputTextAppend),
    InputAudioEnd(InputAudioEnd),
    CommandResults(CommandResults),
    InputNack(InputNack),
    TaskActivate(TaskAction),
    TaskDismiss(TaskAction),
    TaskFinish(TaskAction),
    ConfirmReply(ConfirmReply),
    DriveReply(DriveReply),
    ClientState(ClientState),
    FrameMeta(FrameMeta),
    LiveStart(LiveStart),
    LiveStop,
    AxResult(AxResult),
    AxElements(AxElements),
    MemorySet(MemorySet),
    RoutinesSet(RoutinesSet),
    AnswerInsert(AnswerInsert),
    DrawEvent(DrawEvent),
    ProvidersList,
    ProvidersSet(ProvidersSet),
    ProvidersConsent(ProvidersConsent),
    ProvidersCheck(ProvidersCheck),
    OllamaPull(OllamaPull),
    OllamaCancel,
    UndoPrepared(UndoPrepared),
    UndoRestored(UndoRestored),
    ReminderAnswer(ReminderAnswer),
    ScreenText(ScreenText),
    UndoRequest(UndoRequest),
    UndoKeep(UndoTaskRef),
    TaskAgain(UndoTaskRef),
    ReceiptGet(UndoTaskRef),
    UndoPreview,
    DemoStart,
    ScreenLock(crate::ScreenLock),
    TaskContinue,
}

/// One received text frame: the envelope's fields and the decoded event.
#[derive(Debug, Clone, PartialEq)]
pub struct Incoming {
    pub id: Option<String>,
    pub session: Option<String>,
    pub ts: f64,
    pub event: ClientEvent,
}

impl ClientEvent {
    /// Decode the `data` of a client event named `kind`. A brain-to-client
    /// name or an unknown name is an error.
    pub fn decode(kind: &str, data: Value) -> Result<ClientEvent, String> {
        fn d<T: serde::de::DeserializeOwned>(kind: &str, data: Value) -> Result<T, String> {
            serde_json::from_value(data).map_err(|e| format!("bad {kind} data: {e}"))
        }
        Ok(match kind {
            ev::SESSION_CREATE => ClientEvent::SessionCreate(d(kind, data)?),
            ev::INPUT_TEXT_APPEND => ClientEvent::InputTextAppend(d(kind, data)?),
            ev::INPUT_AUDIO_END => ClientEvent::InputAudioEnd(d(kind, data)?),
            ev::COMMAND_RESULTS => ClientEvent::CommandResults(d(kind, data)?),
            ev::INPUT_NACK => ClientEvent::InputNack(d(kind, data)?),
            ev::TASK_ACTIVATE => ClientEvent::TaskActivate(d(kind, data)?),
            ev::TASK_DISMISS => ClientEvent::TaskDismiss(d(kind, data)?),
            ev::TASK_FINISH => ClientEvent::TaskFinish(d(kind, data)?),
            ev::CONFIRM_REPLY => ClientEvent::ConfirmReply(d(kind, data)?),
            ev::DRIVE_REPLY => ClientEvent::DriveReply(d(kind, data)?),
            ev::CLIENT_STATE => ClientEvent::ClientState(d(kind, data)?),
            ev::FRAME_META => ClientEvent::FrameMeta(d(kind, data)?),
            ev::LIVE_START => ClientEvent::LiveStart(d(kind, data)?),
            ev::LIVE_STOP => d::<Empty>(kind, data).map(|_| ClientEvent::LiveStop)?,
            ev::AX_RESULT => ClientEvent::AxResult(d(kind, data)?),
            ev::AX_ELEMENTS => ClientEvent::AxElements(d(kind, data)?),
            ev::MEMORY_SET => ClientEvent::MemorySet(d(kind, data)?),
            ev::ROUTINES_SET => ClientEvent::RoutinesSet(d(kind, data)?),
            ev::ANSWER_INSERT => ClientEvent::AnswerInsert(d(kind, data)?),
            ev::DRAW_EVENT => ClientEvent::DrawEvent(d(kind, data)?),
            ev::PROVIDERS_LIST => d::<Empty>(kind, data).map(|_| ClientEvent::ProvidersList)?,
            ev::PROVIDERS_SET => ClientEvent::ProvidersSet(d(kind, data)?),
            ev::PROVIDERS_CONSENT => ClientEvent::ProvidersConsent(d(kind, data)?),
            ev::PROVIDERS_CHECK => ClientEvent::ProvidersCheck(d(kind, data)?),
            ev::OLLAMA_PULL => ClientEvent::OllamaPull(d(kind, data)?),
            ev::OLLAMA_CANCEL => d::<Empty>(kind, data).map(|_| ClientEvent::OllamaCancel)?,
            ev::UNDO_PREPARED => ClientEvent::UndoPrepared(d(kind, data)?),
            ev::UNDO_RESTORED => ClientEvent::UndoRestored(d(kind, data)?),
            ev::REMINDER_ANSWER => ClientEvent::ReminderAnswer(d(kind, data)?),
            ev::SCREEN_TEXT => ClientEvent::ScreenText(d(kind, data)?),
            ev::UNDO_REQUEST => ClientEvent::UndoRequest(d(kind, data)?),
            ev::UNDO_KEEP => ClientEvent::UndoKeep(d(kind, data)?),
            ev::TASK_AGAIN => ClientEvent::TaskAgain(d(kind, data)?),
            ev::RECEIPT_GET => ClientEvent::ReceiptGet(d(kind, data)?),
            ev::UNDO_PREVIEW => d::<Empty>(kind, data).map(|_| ClientEvent::UndoPreview)?,
            ev::DEMO_START => d::<Empty>(kind, data).map(|_| ClientEvent::DemoStart)?,
            ev::SCREEN_LOCK => ClientEvent::ScreenLock(d(kind, data)?),
            ev::TASK_CONTINUE => d::<Empty>(kind, data).map(|_| ClientEvent::TaskContinue)?,
            other if BRAIN_TO_CLIENT.contains(&other) => return Err(format!("{other} goes brain to client")),
            other => return Err(format!("unknown event {other}")),
        })
    }

    /// The event name on the wire.
    pub fn kind(&self) -> &'static str {
        match self {
            ClientEvent::SessionCreate(_) => ev::SESSION_CREATE,
            ClientEvent::InputTextAppend(_) => ev::INPUT_TEXT_APPEND,
            ClientEvent::InputAudioEnd(_) => ev::INPUT_AUDIO_END,
            ClientEvent::CommandResults(_) => ev::COMMAND_RESULTS,
            ClientEvent::InputNack(_) => ev::INPUT_NACK,
            ClientEvent::TaskActivate(_) => ev::TASK_ACTIVATE,
            ClientEvent::TaskDismiss(_) => ev::TASK_DISMISS,
            ClientEvent::TaskFinish(_) => ev::TASK_FINISH,
            ClientEvent::ConfirmReply(_) => ev::CONFIRM_REPLY,
            ClientEvent::DriveReply(_) => ev::DRIVE_REPLY,
            ClientEvent::ClientState(_) => ev::CLIENT_STATE,
            ClientEvent::FrameMeta(_) => ev::FRAME_META,
            ClientEvent::LiveStart(_) => ev::LIVE_START,
            ClientEvent::LiveStop => ev::LIVE_STOP,
            ClientEvent::AxResult(_) => ev::AX_RESULT,
            ClientEvent::AxElements(_) => ev::AX_ELEMENTS,
            ClientEvent::MemorySet(_) => ev::MEMORY_SET,
            ClientEvent::RoutinesSet(_) => ev::ROUTINES_SET,
            ClientEvent::AnswerInsert(_) => ev::ANSWER_INSERT,
            ClientEvent::DrawEvent(_) => ev::DRAW_EVENT,
            ClientEvent::ProvidersList => ev::PROVIDERS_LIST,
            ClientEvent::ProvidersSet(_) => ev::PROVIDERS_SET,
            ClientEvent::ProvidersConsent(_) => ev::PROVIDERS_CONSENT,
            ClientEvent::ProvidersCheck(_) => ev::PROVIDERS_CHECK,
            ClientEvent::OllamaPull(_) => ev::OLLAMA_PULL,
            ClientEvent::OllamaCancel => ev::OLLAMA_CANCEL,
            ClientEvent::UndoPrepared(_) => ev::UNDO_PREPARED,
            ClientEvent::UndoRestored(_) => ev::UNDO_RESTORED,
            ClientEvent::ReminderAnswer(_) => ev::REMINDER_ANSWER,
            ClientEvent::ScreenText(_) => ev::SCREEN_TEXT,
            ClientEvent::UndoRequest(_) => ev::UNDO_REQUEST,
            ClientEvent::UndoKeep(_) => ev::UNDO_KEEP,
            ClientEvent::TaskAgain(_) => ev::TASK_AGAIN,
            ClientEvent::ReceiptGet(_) => ev::RECEIPT_GET,
            ClientEvent::UndoPreview => ev::UNDO_PREVIEW,
            ClientEvent::DemoStart => ev::DEMO_START,
            ClientEvent::ScreenLock(_) => ev::SCREEN_LOCK,
            ClientEvent::TaskContinue => ev::TASK_CONTINUE,
        }
    }
}

impl Incoming {
    /// Parse one client text frame.
    pub fn parse(text: &str) -> Result<Incoming, String> {
        let env: Envelope = serde_json::from_str(text).map_err(|e| format!("bad envelope: {e}"))?;
        if !CLIENT_TO_BRAIN.contains(&env.kind.as_str()) {
            return Err(format!("not a client event: {}", env.kind));
        }
        let event = ClientEvent::decode(&env.kind, env.data)?;
        Ok(Incoming {
            id: env.id,
            session: env.session,
            ts: env.ts,
            event,
        })
    }
}

// ------------------------------------------------------------------ brain -> client

#[derive(Serialize, Deserialize, Debug, Clone, Copy, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum SafetyOutcome {
    Allow,
    Confirm,
    Block,
}

/// `computer.safety.started` and `computer.safety.finished`.
#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct SafetyEvent {
    pub cmd_id: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub risk: Option<f64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub outcome: Option<SafetyOutcome>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub reason: Option<String>,
    /// Only on `computer.safety.started` for a line that acts at a point:
    /// where it will act, in pixels of frame `frame_seq` (feedback only).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub target: Option<SafetyTarget>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub frame_seq: Option<u32>,
    /// Only on a second `computer.safety.finished` for a line that sent a
    /// target but was not sent after all: the overlay goes back.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub withdrawn: Option<bool>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct SafetyTarget {
    pub x: f64,
    pub y: f64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub display: Option<u32>,
}

/// Latency of one command, in milliseconds per stage.
#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct ClockReport {
    pub cmd_id: String,
    #[serde(default)]
    pub obs: Option<f64>,
    #[serde(default)]
    pub net: Option<f64>,
    #[serde(default)]
    pub inf: Option<f64>,
    #[serde(default)]
    pub line: Option<f64>,
    #[serde(default)]
    pub disp: Option<f64>,
    #[serde(default)]
    pub app: Option<f64>,
    #[serde(default)]
    pub fb: Option<f64>,
}

#[derive(Serialize, Deserialize, Debug, Clone, Copy, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum InkShape {
    Circle,
    Rect,
    Arrow,
    Line,
    Text,
    Clear,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct InkDraw {
    pub shape: InkShape,
    pub params: Map<String, Value>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub color: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub ttl_ms: Option<u64>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct LiveState {
    pub on: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub provider: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub fps: Option<f64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub audio_rate: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub error: Option<String>,
}

#[derive(Serialize, Deserialize, Debug, Clone, Copy, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum Speaker {
    User,
    Agent,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct LiveTranscript {
    pub role: Speaker,
    pub text: String,
    #[serde(rename = "final", default, skip_serializing_if = "Option::is_none")]
    pub is_final: Option<bool>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct LiveActivity {
    pub who: Speaker,
    pub active: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub interrupted: Option<bool>,
}

/// One brain envelope as JSON text: brain frames always carry id, session and ts.
pub fn encode_brain(kind: &str, id: &str, session: &str, ts: f64, data: &impl Serialize) -> Result<String, String> {
    if !BRAIN_TO_CLIENT.contains(&kind) {
        return Err(format!("not a brain event: {kind}"));
    }
    let env = Envelope {
        kind: kind.to_string(),
        id: Some(id.to_string()),
        session: Some(session.to_string()),
        ts,
        data: serde_json::to_value(data).map_err(|e| e.to_string())?,
    };
    serde_json::to_string(&env).map_err(|e| e.to_string())
}
