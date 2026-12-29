//! One client session with the brain: send frames and element tables, run the
//! brain's commands through the mode gate, answer confirmations and queries.
//!
//! Defaults are the safe ones: dry-run mode (plan, post nothing), full-screen
//! capture unless the user picks Private mode, confirmations denied by a
//! client without UI, Esc twice stops everything.

use std::collections::{HashSet, VecDeque};
use std::time::{Duration, Instant};

use serde::Serialize;
use serde_json::{Value, json};

use crate::backend::{AxAction, Backends};
use crate::lines::{self, Line};
use crate::media::{self, MediaKind};
use crate::owner;
use crate::plan::{self, Mapping};
use crate::privacy::{self, AxNode, CaptureScope, FrameGuard, TargetBinding};
use crate::protocol::brain::AxFocus;
use crate::protocol::*;
use crate::safety::{self, ConfirmPolicy, Decision, InputArbiter, UserEvent};
use crate::transport::{Incoming, Transport, deadline_after};
use crate::typed::without_typed_text;
use crate::ui::{AnswerSource, AudioMsg, AudioSource, ConfirmAnswer, DrawOp, Exact, UiEvent, UiObserver};
use crate::undo::{self as undoing, Did, Subject};

#[derive(Debug, Clone)]
pub struct ClientConfig {
    /// `client` in session.create, e.g. "openpa-windows/0.2".
    pub client_name: String,
    pub mode: Mode,
    pub scope: CaptureScope,
    pub drive_consent: bool,
    pub confirm: ConfirmPolicy,
    /// `platform` in session.create (macos, windows, linux): the brain plans
    /// ctrl shortcuts on Windows and Linux. From the client name by default.
    pub platform: Option<String>,
    /// The token the launcher started the brain with. Set: `start` sends
    /// the owner proof and fails unless the brain proves the same token, so
    /// nothing is captured for a program that only holds the port.
    pub owner_token: Option<String>,
    /// Black out the windows of apps never touched in every frame. Always on
    /// in a real client; tests turn it off.
    pub hide_password_managers: bool,
    /// Offer the brain to undo: an app that shows receipts and asks the user.
    /// Used only with `owner_token`: old values go to, and are put back for,
    /// no brain but the one this launch started.
    pub undo: bool,
    /// The app shows what push to talk heard and lets the user fix it.
    pub heard: bool,
    /// The app shows `providers.notice` (an AI that may run out halfway).
    pub notices: bool,
}

impl ClientConfig {
    pub fn new(client_name: &str) -> Self {
        ClientConfig {
            client_name: client_name.to_string(),
            mode: Mode::DryRun,
            scope: CaptureScope::FullScreen { display: 1 },
            drive_consent: false,
            confirm: ConfirmPolicy::Deny,
            platform: platform_of(client_name).map(str::to_string),
            owner_token: None,
            hide_password_managers: true,
            undo: false,
            heard: false,
            notices: false,
        }
    }
}

/// `start` with an owner token, when the brain did not prove it holds it.
pub const NOT_OURS: &str = "brain not verified: the program at the brain's address did not prove it is the brain \
     this launch started, so nothing was sent. Another program may hold the port; close Open PA and start it again";

/// The brain's close reason when it serves only the app that started it
/// (in the brain's server/__init__.py).
const OWNER_ONLY_REASON: &str = "serves only the app that started it";

/// Said instead of a bare close when another Open PA's brain holds the port.
pub const ANOTHER_OPENPA: &str = "another Open PA is running, and its brain serves only the Open PA that started it, \
     so this run sent nothing. Close that Open PA first, then start Open PA again";

fn closed(reason: Option<String>) -> String {
    match reason {
        Some(r) => format!("brain closed the session: {r}"),
        None => "brain closed the session".into(),
    }
}

/// A session refused because another Open PA started the brain gets the
/// plain words; any other error stays as it is.
fn another_openpa(error: String) -> String {
    if error.contains(OWNER_ONLY_REASON) {
        ANOTHER_OPENPA.into()
    } else {
        error
    }
}

/// Drains the user's input since the last call (the OS monitor).
pub type UserMonitor = Box<dyn FnMut() -> Vec<UserEvent>>;

/// Whether the screen is locked or another user has the computer, now.
pub type AwaySource = Box<dyn FnMut() -> bool>;
/// Whether the user pressed Continue since the last call.
pub type ContinueSource = Box<dyn FnMut() -> bool>;

/// The brain knows what starts with `held:` ran nothing.
const HELD_AWAY: &str = "held: the screen is locked";
/// The lock came before the request was sent.
pub const LOCKED_FIRST: &str = "the screen was locked before this started, so nothing was sent; ask again";

/// A key name as the planner reads it: Return or Space, under any alias.
fn submit_key(key: &str) -> Option<&'static str> {
    match key {
        "return" | "enter" | "ret" | "↩" => Some("return"),
        "space" | "spacebar" => Some("space"),
        _ => None,
    }
}

/// Lines whose keys go into the focused field: typing, Return with any
/// modifiers (Ctrl+Return can submit a form), Space with Shift at most
/// (Ctrl+Space and Win+Space are shortcuts), pressed or held.
fn into_focused_field(line: &Line) -> bool {
    match line {
        Line::Type { .. } => true,
        Line::Press { keys } => {
            keys.iter().any(|k| submit_key(k) == Some("return"))
                || (keys.iter().any(|k| submit_key(k) == Some("space"))
                    && keys.iter().all(|k| submit_key(k) == Some("space") || k == "shift"))
        }
        Line::Hold { key } => submit_key(key).is_some(),
        _ => false,
    }
}

/// Typed text that leaves the field (Tab, backtab, Escape or another control
/// character but a line break) and then types or presses more.
fn leaves_field_then_types(line: &Line) -> bool {
    let Line::Type { text } = line else {
        return false;
    };
    let breaks = ['\n', '\r'];
    match text
        .char_indices()
        .find(|(_, ch)| ch.is_control() && !breaks.contains(ch))
    {
        Some((i, ch)) => text[i + ch.len_utf8()..]
            .chars()
            .any(|c| breaks.contains(&c) || !c.is_control()),
        None => false,
    }
}

/// How many frames a command may name. A frame goes out every second while the
/// model thinks, and a local model can think for minutes. An entry is a few
/// numbers; whether the screen has changed since is the brain's `stale_target`.
const KEEP_FRAMES: usize = 1024;
const KEEP_TABLES: usize = 8;
/// How long after a command a focus read is sent again: the brain counts a
/// `client.state` focus only once it arrives 1.2 s after a line that may
/// have moved focus (`FOCUS_REPORT_LAG_S` in server/dispatch.py), plus room
/// for the result to reach it.
pub const FOCUS_SETTLE: Duration = Duration::from_millis(1500);
/// `client.state` `frames_held` while the shared window shows nothing.
const HELD_NO_WINDOW: &str = "the shared window is minimized, hidden or closed";

const POINTER_REFUSAL_HINT: &str =
    "Background pointer input refused. Check that the requested point is inside the target window and unobstructed.";
const KEYBOARD_REFUSAL_HINT: &str = "Background keyboard/text input refused. Check that the target window is still open and the intended field is selected.";

struct InputRefusal {
    cmd_id: String,
    hint: &'static str,
}

/// Only attribute refusals when the plan identifies exactly one input family.
fn refusal_hint(events: &[plan::PlannedEvent]) -> Option<&'static str> {
    let (mut pointer, mut keys) = (false, false);
    for e in events {
        match e {
            plan::PlannedEvent::MouseMove { .. }
            | plan::PlannedEvent::MouseDown { .. }
            | plan::PlannedEvent::MouseUp { .. }
            | plan::PlannedEvent::Scroll { .. } => pointer = true,
            plan::PlannedEvent::KeyDown { .. }
            | plan::PlannedEvent::KeyUp { .. }
            | plan::PlannedEvent::Unicode { .. } => keys = true,
            plan::PlannedEvent::Sleep { .. } => {}
        }
    }
    match (pointer, keys) {
        (true, false) => Some(POINTER_REFUSAL_HINT),
        (false, true) => Some(KEYBOARD_REFUSAL_HINT),
        _ => None,
    }
}

pub struct Client<T: Transport> {
    pub cfg: ClientConfig,
    t: T,
    b: Backends,
    started: Instant,
    ids: u64,
    pub session: Option<String>,
    seq: u32,
    frames: VecDeque<(u32, Mapping)>,
    /// The displays at the last look, and the last picture of an older layout.
    layout: Option<Vec<DisplayInfo>>,
    gone_through: u32,
    guard: FrameGuard,
    tables: VecDeque<(String, Vec<AxElement>)>,
    /// The last table sent, its gate-only rows (`privacy::gate_table`), and
    /// the frame size: the same again goes out as `unchanged`.
    last_table: Option<(Vec<AxElement>, Vec<AxElement>, [u32; 2])>,
    table_serial: u32,
    arbiter: InputArbiter,
    /// Successful Background actions not yet answered with a fresh frame (public #549).
    background_actions: u8,
    /// Commands not finished yet, the running one first.
    queue: VecDeque<WireCommand>,
    /// When the `wait` at the front of the queue is over.
    wake: Option<Instant>,
    /// Results not sent yet.
    finished: Vec<CommandResult>,
    stopped: bool,
    /// A Drive request is in flight, also between command batches (while the
    /// planner thinks): user input then stops it (see `on_user_event`).
    driving: bool,
    /// The OS user-input monitor (low-level hooks on Windows), polled between
    /// brain messages and before every command, so takeover and Esc twice
    /// fire while a batch runs.
    monitor: Option<UserMonitor>,
    away_source: Option<AwaySource>,
    continue_source: Option<ContinueSource>,
    /// The user is away: nothing is captured, read, asked or done.
    away: bool,
    /// The brain waits for the user's Continue (`task.hold`).
    paused: bool,
    /// A lock ended this session: it has no Continue button.
    pub(crate) locked_out: bool,
    /// Continue was pressed: the next capture is due at once.
    pub(crate) look_again: bool,
    /// Cut-off tasks the brain offers to start again in this session.
    pub(crate) offered: HashSet<String>,
    /// `task.again` was sent and the brain has not taken or refused it yet.
    pub(crate) starting: bool,
    /// The last pixel click this client posted, with the frame it was in:
    /// a password field under it has focus for the `type` after it.
    clicked: Option<((i64, i64), Mapping)>,
    /// The last element line acted on a password field (`focus #N`,
    /// `press #N`, a confirmed `type #N`).
    secure_focus: bool,
    /// Local-only notes (never sent to the brain or a model).
    pub log: Vec<String>,
    pub said: Vec<String>,
    pub labels: Vec<String>,
    pub results: Vec<CommandResult>,
    /// Local Windows diagnostics, kept separate from the session log and wire results.
    refusals: Vec<InputRefusal>,
    /// The id of the last command this client ran (`ax_focus.after_cmd`).
    last_ran: Option<String>,
    /// When it ran, and whether the focus read since was sent once that long
    /// ago that the brain counts it (`FOCUS_SETTLE`).
    last_ran_at: Option<Instant>,
    focus_settled: bool,
    /// The `ax_focus` of the last `client.state` sent (None: none, as before
    /// the first report).
    reported_focus: Option<AxFocus>,
    /// The brain was told that no picture comes (`HELD_NO_WINDOW`).
    held_no_window: bool,
    /// What [`Client::keep_alive`] read and did not act on, oldest first;
    /// `pump` hands it over before reading the socket again.
    unread: VecDeque<Result<Incoming, String>>,
    /// A UI's view of the session (labels, speech, drawings, confirmations).
    observer: Option<UiObserver>,
    answers: Option<AnswerSource>,
    /// Confirmations waiting for the user (policy Ask), with their deadline.
    pending: Vec<(String, Instant)>,
    /// Where the bound app's password fields were at the last element table (frame pixels).
    secure: Vec<[i64; 4]>,
    /// Push-to-talk audio from the app (voice sessions).
    audio: Option<AudioSource>,
    audio_seq: u32,
    /// The last `audio*` error the brain reported (no speech heard, busy, ...).
    pub audio_error: Option<String>,
    /// The brain said it keeps a journal for this session.
    undo_on: bool,
    /// `receipt.show` came.
    pub(crate) receipt_seen: bool,
    /// The words were cut or unsure: this session runs nothing.
    pub(crate) unheard: bool,
    /// The running command may have reached the app.
    posted: bool,
}

/// Messages `keep_alive` holds at most; past that it stops reading (TCP holds
/// the brain back) until `pump` catches up.
const KEEP_UNREAD: usize = 256;

impl<T: Transport> Client<T> {
    pub fn new(cfg: ClientConfig, t: T, b: Backends) -> Self {
        let guard = FrameGuard::new(&cfg.scope);
        Client {
            cfg,
            t,
            b,
            started: Instant::now(),
            ids: 0,
            session: None,
            seq: 0,
            frames: VecDeque::new(),
            layout: None,
            gone_through: 0,
            guard,
            tables: VecDeque::new(),
            last_table: None,
            table_serial: 0,
            arbiter: InputArbiter::new(),
            background_actions: 0,
            queue: VecDeque::new(),
            wake: None,
            finished: Vec::new(),
            stopped: false,
            driving: false,
            monitor: None,
            away_source: None,
            continue_source: None,
            away: false,
            paused: false,
            locked_out: false,
            look_again: false,
            offered: HashSet::new(),
            starting: false,
            clicked: None,
            secure_focus: false,
            log: Vec::new(),
            said: Vec::new(),
            labels: Vec::new(),
            results: Vec::new(),
            refusals: Vec::new(),
            last_ran: None,
            last_ran_at: None,
            focus_settled: true,
            reported_focus: None,
            held_no_window: false,
            unread: VecDeque::new(),
            observer: None,
            answers: None,
            pending: Vec::new(),
            secure: Vec::new(),
            audio: None,
            audio_seq: 0,
            audio_error: None,
            undo_on: false,
            receipt_seen: false,
            unheard: false,
            posted: false,
        }
    }

    /// Read the brain socket for up to `timeout` without acting on anything:
    /// reading is what answers the brain's keepalive pings (the WebSocket
    /// library sends the pong on its next read). What arrives is held for
    /// `pump`, so a wait outside the session loop (the consent question) keeps
    /// the session open and acts on nothing before the user said yes. Stops
    /// reading once the brain closed or the socket failed.
    pub fn keep_alive(&mut self, timeout: Duration) {
        if self.unread.len() >= KEEP_UNREAD || matches!(self.unread.back(), Some(Ok(Incoming::Closed)) | Some(Err(_))) {
            return;
        }
        match self.t.recv(timeout) {
            Ok(None) => {}
            Ok(Some(m)) => self.unread.push_back(Ok(m)),
            Err(e) => self.unread.push_back(Err(e)),
        }
    }

    pub fn now(&self) -> f64 {
        self.started.elapsed().as_secs_f64()
    }

    pub fn stopped(&self) -> bool {
        self.stopped
    }

    fn record_action(&mut self) {
        if self.cfg.mode == Mode::Background {
            self.background_actions = self.background_actions.saturating_add(1);
        }
    }

    /// Successful Background actions since the last call, including those
    /// before a refusal (public #549: each gets a fresh frame).
    pub(crate) fn take_background_actions(&mut self) -> u8 {
        std::mem::take(&mut self.background_actions)
    }

    fn send(&mut self, kind: &str, data: &impl Serialize) -> Result<(), String> {
        self.ids += 1;
        let text = encode(kind, self.session.as_deref(), self.now(), self.ids, data);
        self.t.send_text(text)
    }

    fn binding(&self) -> Option<TargetBinding> {
        self.cfg.scope.binding()
    }

    /// The process is on the list of apps Open PA never touches.
    fn never_touch(&self, target: Option<TargetBinding>) -> bool {
        target.is_some_and(|t| self.b.probe.never_touch(t.pid))
    }

    /// The target's controls; none for an app on that list.
    fn read_tree(
        &mut self,
        target: TargetBinding,
        region: [f64; 4],
        frame: [u32; 2],
    ) -> Result<Vec<privacy::AxNode>, String> {
        if self.never_touch(Some(target)) {
            return Ok(Vec::new());
        }
        self.b.ax.tree(target, region, frame)
    }

    /// Send `session.create` and wait for `session.created`.
    pub fn start(&mut self, timeout: Duration) -> Result<SessionCreated, String> {
        let mut modes = vec![Mode::DryRun];
        if self.cfg.mode != Mode::DryRun {
            modes.push(self.cfg.mode);
        }
        let target_app = match &self.cfg.scope {
            CaptureScope::Private { name, .. } => Some(name.clone()),
            CaptureScope::FullScreen { .. } => None,
        };
        let mut capabilities = vec![CAPABILITIES[0].to_string(), OUTCOME_CAPABILITY.to_string()];
        if target_app.is_some() {
            capabilities.push(CAPABILITIES[1].to_string()); // element tables need a bound target
        }
        let offers_undo = self.cfg.undo && self.cfg.owner_token.is_some() && self.b.ax.with_undo(&mut |_| {});
        if offers_undo {
            capabilities.push(UNDO_CAPABILITY.to_string());
        }
        if self.cfg.heard {
            capabilities.push(HEARD_CAPABILITY.to_string());
        }
        if self.cfg.notices {
            capabilities.push(crate::protocol::PROVIDERS_CAPABILITY.to_string());
        }
        // The brain uses the first display until the frame metadata arrives.
        let mut displays = self.b.capture.displays();
        if self.cfg.platform.as_deref() == Some("windows")
            && let CaptureScope::Private { display, .. } = self.cfg.scope
            && let Some(index) = displays.iter().position(|d| d.id == display)
        {
            displays[..=index].rotate_right(1);
        }
        let mut create = SessionCreate {
            client: self.cfg.client_name.clone(),
            displays,
            modes,
            mode: self.cfg.mode,
            input_backend: if self.cfg.mode.posts_nothing() {
                "dry-run".into()
            } else {
                self.b.input.name().into()
            },
            target_app,
            capabilities,
            drive_consent: (self.cfg.mode == Mode::Drive).then_some(self.cfg.drive_consent),
            platform: self.cfg.platform.clone(),
            owner_nonce: None,
            owner_proof: None,
        };
        let mut expected = None;
        if let Some(token) = &self.cfg.owner_token {
            let nonce = owner::random_hex()?;
            create.owner_proof = Some(owner::proof(token, owner::Role::App, &nonce));
            expected = Some(owner::proof(token, owner::Role::Brain, &nonce));
            create.owner_nonce = Some(nonce);
        }
        self.send(ev::SESSION_CREATE, &create)?;
        // No arithmetic that can panic (public #3210): a huge timeout does
        // not overflow the deadline, and the time left is zero, not a panic,
        // when the deadline passes between the check and the subtraction.
        let deadline = deadline_after(timeout);
        let left = || deadline.saturating_duration_since(Instant::now());
        let Some(expected) = expected else {
            while Instant::now() < deadline {
                let event = self.pump(left()).map_err(another_openpa)?;
                if let Some(BrainEvent::SessionCreated(c)) = event {
                    return Ok(c);
                }
            }
            return Err("no session.created from the brain".into());
        };
        // Until the brain proves the token, nothing it sends is acted on:
        // only session.created is read and every other event is dropped (no
        // command runs, no element table or confirmation reply goes out), as
        // in the Mac app. A brain started with a token closes a session that
        // does not prove it; one that does not answer is no more ours.
        while Instant::now() < deadline {
            let text = match self.t.recv(left()) {
                Ok(None) | Ok(Some(Incoming::Binary(_))) => continue,
                Ok(Some(Incoming::Text(t))) => t,
                Ok(Some(Incoming::Closed)) => {
                    let why = closed(self.t.close_reason());
                    return Err(another_openpa(format!("{NOT_OURS} ({why})")));
                }
                Err(e) => return Err(format!("{NOT_OURS} ({e})")),
            };
            let Ok(BrainEvent::SessionCreated(c)) = BrainEvent::parse(&text) else {
                continue;
            };
            if !c.owner_proof.as_deref().is_some_and(|p| owner::matches(p, &expected)) {
                return Err(NOT_OURS.into());
            }
            self.handle(&BrainEvent::SessionCreated(c.clone()))?;
            self.undo_on = offers_undo && c.undo == Some(true);
            return Ok(c);
        }
        Err(format!("{NOT_OURS} (no session.created from the brain)"))
    }

    /// The earlier exchanges of an explicit follow-up, as the session's memory
    /// (the brain gives it to the planner as untrusted context).
    pub(crate) fn send_memory(&mut self, context: &str) -> Result<(), String> {
        self.send("memory.set", &json!({ "text": context }))
    }

    pub fn send_text(&mut self, text: &str) -> Result<(), String> {
        self.driving = self.cfg.mode == Mode::Drive;
        self.send(ev::INPUT_TEXT_APPEND, &json!({ "text": text }))
    }

    /// Capture and send one frame if the scope allows it, then the target's
    /// element table (Private mode). Returns whether a frame was sent.
    pub fn capture_once(&mut self) -> Result<bool, String> {
        self.poll_away()?;
        if self.stopped || self.away || self.guard.tripped().is_some() {
            return Ok(false);
        }
        // Live layout first (#748): bounds, windows and input must agree
        // with the OS right now, not with startup coordinates.
        self.note_layout();
        let display = self.cfg.scope.display();
        let bounds = self.b.capture.display_bounds(display).ok_or("unknown display")?;
        let windows = self.b.capture.windows();
        let mut plan = match privacy::plan_capture(&self.cfg.scope, bounds, &windows) {
            Ok(p) => p,
            Err(why) => {
                self.log.push(format!("no frame: {why:?}"));
                self.hold_frames(true)?;
                return Ok(false);
            }
        };
        if self.cfg.hide_password_managers {
            // Read before the grab; the backend reads again after it (CapturePlan::hidden_after_grab).
            plan.hide = privacy::hidden_rects(
                &self.b.capture.password_manager_windows_for(plan.target_pid),
                plan.region,
            );
            plan.hide_password_managers = true;
        }
        // Commands run in this same loop, so every input acknowledged so far
        // was posted before this instant and none during the grab.
        let captured = self.now();
        let frame = self.b.capture.grab(display, &plan)?;
        if !self.guard.allow(frame.owner, self.b.probe.as_ref()) {
            self.log
                .push(format!("capture stopped: {}", self.guard.tripped().unwrap_or("guard")));
            return Ok(false);
        }
        // The grab can block: a stop that came meanwhile keeps the frame here.
        self.poll_user()?;
        if self.stopped || self.away {
            return Ok(false);
        }
        // Before the picture: the brain takes the next one after this as fresh.
        self.hold_frames(false)?;
        self.seq += 1;
        let seq = self.seq;
        let size = [frame.width, frame.height];
        self.t
            .send_binary(media::encode(MediaKind::ScreenFrame, self.now(), seq, &frame.jpeg))?;
        let private = plan.keep.is_some();
        let meta = FrameMeta {
            seq,
            width: frame.width,
            height: frame.height,
            display,
            scale: frame.width as f64 / plan.region[2],
            changed_rect: None,
            region: private.then_some(plan.region),
            windows: plan.windows,
            // A frame drawn before an input shows nothing of it, however late it is read (freefall 1733).
            captured: Some(match frame.drawn {
                Some(t) => captured.min(t.saturating_duration_since(self.started).as_secs_f64()),
                None => captured,
            }),
        };
        self.send(ev::FRAME_META, &meta)?;
        self.frames.push_back((
            seq,
            Mapping {
                region: plan.region,
                frame: size,
            },
        ));
        while self.frames.len() > KEEP_FRAMES {
            self.frames.pop_front();
        }
        if let Some(target) = self.binding() {
            self.send_table(target, seq, plan.region, size)?;
        }
        Ok(true)
    }

    /// The displays as they are now. When one was unplugged, moved or changed
    /// its size, a point on an earlier picture is somewhere else (freefall 3007).
    fn note_layout(&mut self) {
        self.b.capture.refresh();
        let now = self.b.capture.displays();
        if self.layout.as_ref().is_some_and(|before| *before != now) {
            self.gone_through = self.seq;
        }
        self.layout = Some(now);
    }

    /// Tell the brain, once, that the last picture is not the current screen,
    /// or that pictures come again (freefall 3401).
    fn hold_frames(&mut self, held: bool) -> Result<(), String> {
        if self.held_no_window == held {
            return Ok(());
        }
        self.held_no_window = held;
        self.send_state(self.b.input.held(), Point { x: 0.0, y: 0.0 }, None)
    }

    fn send_table(&mut self, target: TargetBinding, seq: u32, region: [f64; 4], size: [u32; 2]) -> Result<(), String> {
        let tree = self.read_tree(target, region, size)?;
        // The read can block too: after a stop, nothing it read is sent.
        self.poll_user()?;
        if self.stopped || self.away {
            return Ok(());
        }
        self.secure = privacy::secure_rects(&tree, target);
        self.report_focus(&tree, target)?;
        let (elements, truncated) = privacy::element_table(&tree, target, size);
        let offscreen = privacy::gate_table(&tree, target, size, &elements);
        if self.last_table.as_ref() == Some(&(elements.clone(), offscreen.clone(), size))
            && let Some((table, _)) = self.tables.back()
        {
            let table = table.clone();
            return self.send(
                ev::AX_ELEMENTS,
                &AxElements {
                    table,
                    frame_seq: seq,
                    frame: size,
                    elements: None,
                    truncated: None,
                    unchanged: Some(true),
                    offscreen: None,
                },
            );
        }
        self.table_serial += 1;
        let table = format!("t{}", self.table_serial);
        self.tables.push_back((table.clone(), elements.clone()));
        while self.tables.len() > KEEP_TABLES {
            self.tables.pop_front();
        }
        self.last_table = Some((elements.clone(), offscreen.clone(), size));
        self.send(
            ev::AX_ELEMENTS,
            &AxElements {
                table,
                frame_seq: seq,
                frame: size,
                elements: Some(elements),
                truncated: truncated.then_some(true),
                unchanged: None,
                offscreen: (!offscreen.is_empty()).then_some(offscreen),
            },
        )
    }

    /// Receive and handle at most one message, and carry on after a `wait`
    /// that is over. Returns early when a `wait` ends before `timeout`.
    pub fn pump(&mut self, timeout: Duration) -> Result<Option<BrainEvent>, String> {
        self.poll_away()?;
        self.poll_confirms()?;
        self.poll_audio()?;
        let left = |t: Instant| t.saturating_duration_since(Instant::now());
        let timeout = self.wake.map_or(timeout, |t| timeout.min(left(t)));
        let incoming = match self.unread.pop_front() {
            Some(unread) => Some(unread?),
            None => self.t.recv(timeout)?,
        };
        let text = match incoming {
            // Only when nothing has arrived: a stop already sent comes first.
            None => return self.run_queue().map(|_| None),
            Some(Incoming::Binary(_)) => return Ok(None), // agent voice: not in this skeleton
            Some(Incoming::Closed) => return Err(closed(self.t.close_reason())),
            Some(Incoming::Text(t)) => t,
        };
        let event = BrainEvent::parse(&text)?;
        self.handle(&event)?;
        Ok(Some(event))
    }

    fn handle(&mut self, event: &BrainEvent) -> Result<(), String> {
        match event {
            BrainEvent::SessionCreated(c) => self.session = Some(c.session.clone()),
            BrainEvent::Label(l) => {
                if matches!(l.label.as_str(), "Paused" | "Listening") {
                    // The task ended. As on macOS, what is left never runs and
                    // nothing stays held; the brain forgets its holds here too.
                    self.driving = false;
                    self.queue.clear();
                    self.wake = None;
                    self.release_input();
                }
                self.labels.push(l.label.clone());
                self.notify(UiEvent::Label {
                    label: l.label.clone(),
                    detail: l.detail.clone(),
                });
            }
            BrainEvent::Say(s) => {
                self.said.push(s.text.clone());
                self.notify(UiEvent::Say {
                    text: s.text.clone(),
                    say: s.say.clone(),
                });
            }
            BrainEvent::Error(e) => {
                // An app keeps this message in its history: typed text stays out, as in the log.
                let message = without_typed_text(&e.message);
                if e.code.starts_with("audio") {
                    self.audio_error = Some(message.clone());
                }
                self.log
                    .push(without_typed_text(&format!("brain error {}: {}", e.code, e.message)));
                self.notify(UiEvent::Error {
                    code: e.code.clone(),
                    message,
                });
            }
            BrainEvent::Commands(c) => {
                self.queue.extend(c.cmds.iter().cloned());
                self.run_queue()?;
            }
            // Asked again when the user is back: nobody may answer now.
            BrainEvent::ConfirmRequest(_) if self.away && !self.stopped => {}
            BrainEvent::ConfirmRequest(r) if self.cfg.confirm == ConfirmPolicy::Ask && !self.stopped => {
                // The user decides: no reply until answered; no answer is a denial.
                let wait = Duration::try_from_secs_f64(r.countdown_s.clamp(0.0, 600.0)).unwrap_or(Duration::ZERO);
                self.pending.push((r.confirm_id.clone(), Instant::now() + wait));
                // The user sees the line as it is; the log keeps a typed value's length.
                self.log
                    .push(without_typed_text(&format!("confirm asked: {}", r.summary)));
                self.notify(UiEvent::Confirm {
                    confirm_id: r.confirm_id.clone(),
                    summary: r.summary.clone(),
                    countdown_s: r.countdown_s,
                    exact: r.action_class.map(|class| Exact {
                        class,
                        action: r.action.clone().unwrap_or_default(),
                        target: r.target.clone().unwrap_or_default(),
                        content: r.content.clone().unwrap_or_default(),
                        parts: r.parts.clone(),
                    }),
                });
            }
            BrainEvent::ConfirmRequest(r) => {
                let approved = self.cfg.confirm == ConfirmPolicy::Approve && !self.stopped;
                // The summary is the line asked about: a typed value prints as its length.
                self.log
                    .push(without_typed_text(&format!("confirm {:?}: {}", approved, r.summary)));
                self.send(
                    ev::CONFIRM_REPLY,
                    &ConfirmReply {
                        confirm_id: r.confirm_id.clone(),
                        approved,
                        by: None,
                    },
                )?;
            }
            BrainEvent::AxQuery(_) if self.away => {}
            BrainEvent::AxQuery(q) => {
                // Only the bound target's elements; without one, nothing (no other app is read).
                let (elements, frame) = match (self.binding(), self.frames.back().map(|(_, m)| *m)) {
                    (Some(target), Some(m)) => {
                        let tree = self.read_tree(target, m.region, m.frame)?;
                        (privacy::element_table(&tree, target, m.frame).0, Some(m.frame))
                    }
                    _ => (Vec::new(), None),
                };
                let app = match &self.cfg.scope {
                    CaptureScope::Private { name, .. } => Some(name.clone()),
                    CaptureScope::FullScreen { .. } => None,
                };
                self.send(
                    ev::AX_RESULT,
                    &AxResult {
                        query_id: q.query_id.clone(),
                        app,
                        elements,
                        frame,
                    },
                )?;
            }
            BrainEvent::TaskUpdated(t) => self.notify(UiEvent::Task {
                // Not done: it waits for the user's answer (freefall 3442).
                state: match t.outcome.as_deref() {
                    Some("needs_input") if t.state == "done" => "needs_input".into(),
                    _ => t.state.clone(),
                },
                title: t.title.clone(),
            }),
            // Nobody offered undo: nothing is read or written for it.
            BrainEvent::UndoPrepare(_)
            | BrainEvent::UndoRestore(_)
            | BrainEvent::UndoReport(_)
            | BrainEvent::UndoRecover(_)
            | BrainEvent::Receipt(_)
                if !self.undo_on => {}
            BrainEvent::UndoPrepare(p) => {
                let answer = self.undo_prepare(&p.id, &p.cmd);
                self.send(ev::UNDO_PREPARED, &answer)?;
            }
            BrainEvent::UndoRestore(r) => {
                let answer = self.undo_restore(r)?;
                self.send(ev::UNDO_RESTORED, &answer)?;
            }
            BrainEvent::UndoReport(r) => self.notify(UiEvent::UndoReport { report: r.clone() }),
            BrainEvent::UndoRecover(r) => {
                let again = r.tasks.iter().filter(|t| t.again == Some(true));
                self.offered = again.map(|t| t.task.clone()).collect();
                self.notify(UiEvent::UndoRecover { tasks: r.tasks.clone() });
            }
            BrainEvent::Receipt(r) => {
                self.receipt_seen = true;
                self.notify(UiEvent::Receipt {
                    receipt: r.receipt.clone(),
                });
            }
            BrainEvent::TaskHold(h) => {
                self.paused = h.state == HoldState::Paused;
                self.notify(UiEvent::Hold { state: h.state });
            }
            BrainEvent::Heard(h) => {
                self.unheard = h.status != HeardStatus::Run;
                self.notify(UiEvent::Heard { heard: h.clone() });
            }
            BrainEvent::ProvidersNotice(n) => self.notify(UiEvent::Notice {
                message: n.message.clone(),
            }),
            // The AI list has its own connection (settings_link).
            BrainEvent::Providers(_)
            | BrainEvent::ProvidersChecked(_)
            | BrainEvent::OllamaProgress(_)
            | BrainEvent::Other(_) => {}
        }
        Ok(())
    }

    /// The brain keeps a journal for this session.
    pub fn undo_on(&self) -> bool {
        self.undo_on
    }

    /// What a line is about to touch, as undo reads it.
    fn undo_subject(&self, c: &WireCommand, line: &Line) -> Subject {
        let row = || {
            let r = c.element.as_ref()?;
            let (_, table) = self.tables.iter().find(|(t, _)| *t == r.table)?;
            table.iter().find(|e| e.n == Some(r.n)).cloned()
        };
        match line {
            Line::TypeElement { .. } => row().map_or(Subject::Nothing, Subject::Field),
            Line::PressElement { .. } => row().map_or(Subject::Nothing, Subject::PressRow),
            Line::Type { .. } | Line::Press { .. } => Subject::Keys,
            Line::Click {
                x,
                y,
                button: lines::Button::Left,
                ..
            }
            | Line::Double { x, y } => c
                .frame_seq
                .or(c.seq)
                .and_then(|seq| self.frames.iter().find(|(s, _)| *s == seq))
                .and_then(|(_, m)| m.to_global(*x, *y).ok())
                .map_or(Subject::Nothing, |(x, y)| Subject::PressAt(x, y)),
            _ => Subject::Nothing,
        }
    }

    /// `undo.prepare`: read the old value. Changes nothing.
    fn undo_prepare(&mut self, id: &str, c: &WireCommand) -> undo::UndoPrepared {
        if self.stopped || self.away {
            return undoing::refused(id, "stopped");
        }
        let (Some(target), Ok(line), false) = (self.binding(), lines::parse(&c.line), self.cfg.mode.posts_nothing())
        else {
            return undoing::refused(id, "not_supported");
        };
        if self.never_touch(Some(target)) {
            return undoing::refused(id, "not_supported");
        }
        let subject = self.undo_subject(c, &line);
        let mut out = None;
        self.b
            .ax
            .with_undo(&mut |u| out = Some(u.prepare(id, target, &subject)));
        out.unwrap_or_else(|| undoing::refused(id, "not_supported"))
    }

    /// Right before a journalled line acts: is what it lands on still as the
    /// brain was told? If not, nothing is changed and the brain looks again.
    fn undo_check(&mut self, c: &WireCommand, line: &Line) -> Result<(), String> {
        let (Some(id), Some(target), true) = (&c.journal_id, self.binding(), self.undo_on) else {
            return Ok(());
        };
        let subject = self.undo_subject(c, line);
        let mut why = None;
        self.b.ax.with_undo(&mut |u| why = u.changed(id, target, &subject));
        match why {
            None => Ok(()),
            Some(why) => {
                self.log.push(format!("{}: {why}; nothing was changed", c.cmd_id));
                Err("stale_target".into())
            }
        }
    }

    /// What a journalled line did, read back from the control.
    fn undo_after(&mut self, id: &str, line: &str, outcome: &Result<Value, String>) -> undo::UndoOutcome {
        let parsed = lines::parse(line).ok();
        let did = Did {
            ok: outcome.is_ok(),
            posted: self.posted,
            via: outcome.as_ref().ok().and_then(|o| o["via"].as_str()).unwrap_or(""),
            typed: match &parsed {
                Some(Line::Type { text } | Line::TypeElement { text, .. }) => Some(text),
                _ => None,
            },
        };
        let mut out = None;
        self.b.ax.with_undo(&mut |u| out = Some(u.after(id, did)));
        out.unwrap_or(undo::UndoOutcome {
            id: id.to_string(),
            after: None,
            outcome: if self.posted {
                undo::Happened::Unknown
            } else {
                undo::Happened::Failed
            },
            target: None,
        })
    }

    /// `undo.restore`: put a value back. Esc twice stops it between any two
    /// steps; nothing is written after that.
    fn undo_restore(&mut self, r: &undo::UndoRestore) -> Result<undo::UndoRestored, String> {
        let failed = undo::UndoRestored {
            id: r.id.clone(),
            outcome: undo::Restored::Failed,
            now: None,
        };
        // Put on the list since the action: not even an undo touches it.
        if self.stopped || self.away || r.target.pid.is_some_and(|pid| self.b.probe.never_touch(pid)) {
            return Ok(failed);
        }
        let mut monitor = self.monitor.take();
        let mut away = self.away_source.take();
        let mut arbiter = self.arbiter.clone();
        let (mut seen, mut stop) = (Vec::new(), false);
        let only = self.binding();
        let mut out = None;
        self.b.ax.with_undo(&mut |u| {
            out = Some(u.restore(r, only, &mut || {
                stop |= away.as_mut().is_some_and(|a| a());
                for e in monitor.as_mut().map(|m| m()).unwrap_or_default() {
                    stop |= arbiter.observe(e, false) == Decision::KillAll;
                    seen.push(e);
                }
                stop
            }));
        });
        self.monitor = monitor;
        self.away_source = away;
        for e in seen {
            self.on_user_event(e)?;
        }
        Ok(out.unwrap_or(failed))
    }

    /// The user's own undo buttons (`undo.request`, `receipt.get`, ...).
    pub(crate) fn send_undo(&mut self, ask: &crate::runner::UndoAsk) -> Result<(), String> {
        use crate::runner::UndoAsk;
        let task = |t: &String| undo::UndoTaskRef { task: t.clone() };
        let request = |scope, task, ask_old| undo::UndoRequest { scope, task, ask_old };
        match ask {
            UndoAsk::Last => self.send(ev::UNDO_REQUEST, &request(undo::UndoScope::Last, None, false)),
            UndoAsk::Task(t) => self.send(
                ev::UNDO_REQUEST,
                &request(undo::UndoScope::Task, Some(t.clone()), false),
            ),
            UndoAsk::Asked(t) => self.send(ev::UNDO_REQUEST, &request(undo::UndoScope::Task, Some(t.clone()), true)),
            UndoAsk::Preview => self.send(ev::UNDO_PREVIEW, &json!({})),
            UndoAsk::Keep(t) => self.send(ev::UNDO_KEEP, &task(t)),
            UndoAsk::Receipt(t) => self.send(ev::RECEIPT_GET, &task(t)),
            UndoAsk::Demo => self.send(ev::DEMO_START, &json!({})),
            UndoAsk::Recover => Ok(()), // the brain says it unasked
        }
    }

    /// The user's click on Start again, in the session that runs the task.
    pub(crate) fn send_again(&mut self, task: &str) -> Result<(), String> {
        self.send(ev::TASK_AGAIN, &undo::UndoTaskRef { task: task.into() })
    }

    /// A UI's view of the session. Events are delivered on the session's thread.
    pub fn set_observer(&mut self, observer: UiObserver) {
        self.observer = Some(observer);
    }

    /// Where the user's answers to confirmations (policy Ask) come from.
    pub fn set_answer_source(&mut self, source: AnswerSource) {
        self.answers = Some(source);
    }

    /// Where push-to-talk audio comes from (a voice session).
    pub fn set_audio_source(&mut self, source: AudioSource) {
        self.audio = Some(source);
    }

    pub(crate) fn has_audio_source(&self) -> bool {
        self.audio.is_some()
    }

    /// Send one chunk of 24 kHz mono PCM16 (little endian) as `audio_in`.
    pub fn send_audio(&mut self, pcm: &[u8]) -> Result<(), String> {
        if self.stopped || self.away || pcm.is_empty() {
            return Ok(());
        }
        self.audio_seq += 1;
        let frame = media::encode(MediaKind::AudioIn, self.now(), self.audio_seq, pcm);
        self.t.send_binary(frame)
    }

    /// The key came up: the brain transcribes what it was sent.
    /// `clipped`: the recording was cut.
    pub fn end_audio(&mut self, clipped: bool) -> Result<(), String> {
        if self.stopped {
            return Ok(());
        }
        if self.away {
            self.audio_error = Some(LOCKED_FIRST.into());
            return Ok(());
        }
        self.driving = self.cfg.mode == Mode::Drive;
        self.audio_error = None;
        self.send(
            ev::INPUT_AUDIO_END,
            &if clipped { json!({"clipped": true}) } else { json!({}) },
        )
    }

    fn poll_audio(&mut self) -> Result<(), String> {
        let msgs = match self.audio.as_mut() {
            Some(a) => a(),
            None => return Ok(()),
        };
        for m in msgs {
            match m {
                AudioMsg::Chunk(c) => self.send_audio(&c)?,
                AudioMsg::End { clipped } => self.end_audio(clipped)?,
            }
        }
        Ok(())
    }

    fn notify(&mut self, e: UiEvent) {
        if let Some(o) = self.observer.as_mut() {
            o(e);
        }
    }

    /// Reply for a confirmation and tell the UI it is over.
    fn close_confirm(
        &mut self,
        id: &str,
        approved: bool,
        by: Option<undo::By>,
        reason: &'static str,
    ) -> Result<(), String> {
        self.pending.retain(|(p, _)| p != id);
        self.send(
            ev::CONFIRM_REPLY,
            &ConfirmReply {
                confirm_id: id.to_string(),
                approved,
                by: by.filter(|_| self.undo_on),
            },
        )?;
        self.notify(UiEvent::ConfirmClosed {
            confirm_id: id.to_string(),
            approved,
            reason,
        });
        Ok(())
    }

    /// Apply the user's answers; a deadline that passed, or a stop, denies.
    fn poll_confirms(&mut self) -> Result<(), String> {
        if self.pending.is_empty() {
            return Ok(());
        }
        let answers: Vec<ConfirmAnswer> = self.answers.as_mut().map(|a| a()).unwrap_or_default();
        for a in answers {
            // Only a confirmation that is open; an unknown id is ignored.
            if self.pending.iter().any(|(id, _)| *id == a.confirm_id) {
                let approved = a.approved && !self.stopped;
                self.close_confirm(
                    &a.confirm_id,
                    approved,
                    Some(a.by),
                    if self.stopped { "stopped" } else { "answered" },
                )?;
            }
        }
        let now = Instant::now();
        let late: Vec<String> = self
            .pending
            .iter()
            .filter(|(_, d)| *d <= now)
            .map(|(id, _)| id.clone())
            .collect();
        for id in late {
            self.close_confirm(&id, false, None, "timeout")?;
        }
        Ok(())
    }

    /// A confirmation is open: the session waits for the user.
    pub fn waits_for_user(&self) -> bool {
        !self.pending.is_empty() || self.away || self.paused
    }

    fn deny_pending(&mut self) -> Result<(), String> {
        let ids: Vec<String> = self.pending.iter().map(|(id, _)| id.clone()).collect();
        for id in ids {
            self.close_confirm(&id, false, None, "stopped")?;
        }
        Ok(())
    }

    /// The display points a pointer line acts on (the drag's start, then its
    /// end), mapped like drawings. None for other lines or without a frame.
    fn pointer_targets(&self, c: &WireCommand, line: &Line) -> Vec<(f64, f64, &'static str)> {
        let points: Vec<(i64, i64, &'static str)> = match line {
            Line::Move { x, y } => vec![(*x, *y, "move")],
            Line::Click { x, y, .. } => vec![(*x, *y, "click")],
            Line::Double { x, y, .. } => vec![(*x, *y, "double")],
            Line::Scroll { x, y, .. } => vec![(*x, *y, "scroll")],
            Line::Drag { x1, y1, x2, y2 } => vec![(*x1, *y1, "move"), (*x2, *y2, "drag")],
            _ => return Vec::new(),
        };
        let Some(seq) = c.frame_seq.or(c.seq) else {
            return Vec::new();
        };
        let Some(m) = self.frames.iter().find(|(s, _)| *s == seq).map(|(_, m)| *m) else {
            return Vec::new();
        };
        let origin = self
            .b
            .capture
            .display_bounds(self.cfg.scope.display())
            .map_or([0.0, 0.0], |b| [b[0], b[1]]);
        points
            .into_iter()
            .filter_map(|(x, y, action)| {
                m.to_global(x, y)
                    .ok()
                    .map(|(gx, gy)| (gx - origin[0], gy - origin[1], action))
            })
            .collect()
    }

    /// A drawing line in display-local points. The frame the line refers to
    /// gives the scale; `clear` needs none.
    fn draw_op(&self, c: &WireCommand, d: &lines::Draw) -> Result<DrawOp, String> {
        use lines::Draw;
        if matches!(d, Draw::Clear) {
            return Ok(DrawOp::Clear);
        }
        let seq = c.frame_seq.or(c.seq).ok_or("no_frame_mapping")?;
        let m = self
            .frames
            .iter()
            .find(|(s, _)| *s == seq)
            .map(|(_, m)| *m)
            .ok_or("no_frame_mapping")?;
        // Never draw over a password field (the model must not mark it, and a
        // mark must not cover what the user types there).
        let [bx, by, bw, bh] = draw_bounds(d);
        if self
            .secure
            .iter()
            .any(|r| bx < r[0] + r[2] && r[0] < bx + bw && by < r[1] + r[3] && r[1] < by + bh)
        {
            return Err("bad_command: not drawn: it would cover a password field".into());
        }
        let origin = self
            .b
            .capture
            .display_bounds(self.cfg.scope.display())
            .map_or([0.0, 0.0], |b| [b[0], b[1]]);
        let pt = |x: i64, y: i64| -> Result<(f64, f64), String> {
            let (gx, gy) = m.to_global(x, y)?;
            Ok((gx - origin[0], gy - origin[1]))
        };
        let (sx, sy) = (m.region[2] / m.frame[0] as f64, m.region[3] / m.frame[1] as f64);
        Ok(match d {
            Draw::Circle { x, y, r, label } => {
                let (x, y) = pt(*x, *y)?;
                DrawOp::Circle {
                    x,
                    y,
                    r: *r as f64 * sx,
                    label: label.clone(),
                }
            }
            Draw::Arrow { x1, y1, x2, y2, label } => {
                let (x1, y1) = pt(*x1, *y1)?;
                let (x2, y2) = pt(*x2, *y2)?;
                DrawOp::Arrow {
                    x1,
                    y1,
                    x2,
                    y2,
                    label: label.clone(),
                }
            }
            Draw::Highlight { x, y, w, h, label } => {
                // Top-left of the pixel box, not the centre of its first pixel.
                let (cx, cy) = pt(*x, *y)?;
                DrawOp::Highlight {
                    x: cx - 0.5 * sx,
                    y: cy - 0.5 * sy,
                    w: *w as f64 * sx,
                    h: *h as f64 * sy,
                    label: label.clone(),
                }
            }
            Draw::Point { x, y, label } => {
                let (x, y) = pt(*x, *y)?;
                DrawOp::Point {
                    x,
                    y,
                    label: label.clone(),
                }
            }
            Draw::Clear => DrawOp::Clear,
        })
    }

    /// Run queued commands up to a `wait` that is not over, and send their
    /// results. It never sleeps: frames, queries and stop go on meanwhile.
    fn run_queue(&mut self) -> Result<(), String> {
        while let Some(c) = self.queue.front().cloned() {
            // The user moves first: a takeover or Esc twice since the last
            // command NACKs the rest, which then never run.
            if self.poll_user()? != Decision::Ignore {
                break;
            }
            if let Ok(Line::Wait { ms }) = lines::parse(&c.line)
                && !self.stopped
            {
                let now = Instant::now();
                if now < *self.wake.get_or_insert(now + Duration::from_millis(ms)) {
                    break;
                }
                self.wake = None;
            }
            let result = self.execute(&c);
            self.finished.push(result);
            self.queue.pop_front();
        }
        self.send_results()
    }

    fn send_results(&mut self) -> Result<(), String> {
        if self.finished.is_empty() {
            return Ok(());
        }
        let results = std::mem::take(&mut self.finished);
        self.results.extend(results.iter().cloned());
        self.send(ev::COMMAND_RESULTS, &CommandResults { results })
    }

    fn execute(&mut self, c: &WireCommand) -> CommandResult {
        self.posted = false;
        let outcome = self.run(c);
        let undo = match &c.journal_id {
            Some(id) if self.undo_on => Some(self.undo_after(id, &c.line, &outcome)),
            _ => None,
        };
        self.last_ran = Some(c.cmd_id.clone());
        self.last_ran_at = Some(Instant::now());
        self.focus_settled = false;
        let at = self.now();
        match outcome {
            Ok(observed) => CommandResult {
                cmd_id: c.cmd_id.clone(),
                ok: true,
                at,
                error: None,
                observed: Some(observed),
                undo,
            },
            Err(error) => CommandResult {
                cmd_id: c.cmd_id.clone(),
                ok: false,
                at,
                error: Some(error),
                observed: None,
                undo,
            },
        }
    }

    fn run(&mut self, c: &WireCommand) -> Result<Value, String> {
        if self.stopped {
            return Err("bad_command: stopped by the user".into());
        }
        if self.away {
            return Err(HELD_AWAY.into());
        }
        let line = lines::parse(&c.line).map_err(|e| format!("bad_command: {e}"))?;
        if let Line::Draw(d) = &line {
            // Drawings are allowed in every mode and never post input.
            if self.observer.is_none() {
                // Nothing to draw on (the headless clients): `point` is a no-op
                // and the ink lines are refused, as before there was a UI.
                return match d {
                    lines::Draw::Point { .. } => Ok(json!({ "via": "noop" })),
                    _ => Err("bad_command: this client cannot draw".into()),
                };
            }
            let op = self.draw_op(c, d).map_err(|e| {
                if e.starts_with("bad_command") {
                    e
                } else {
                    format!("bad_command: {e}")
                }
            })?;
            self.notify(UiEvent::Draw { op });
            return Ok(json!({ "via": "overlay" }));
        }
        if !line.posts_input() {
            return Ok(json!({ "via": "noop" }));
        }
        let target = self.binding();
        safety::check_mode(self.cfg.mode, c.mode, self.cfg.drive_consent, target.is_some())?;
        // An app on the list of apps never touched. Letting go still works.
        if self.cfg.mode != Mode::DryRun && !matches!(line, Line::Release { .. }) && self.never_touch(target) {
            return Err(privacy::never_touch_error().into());
        }
        if plan::needs_mapping(&line) {
            self.note_layout();
            if c.frame_seq
                .or(c.seq)
                .is_some_and(|seq| 0 < seq && seq <= self.gone_through)
            {
                return Err("stale_target".into());
            }
        }
        for (x, y, action) in self.pointer_targets(c, &line) {
            self.notify(UiEvent::Pointer {
                x,
                y,
                action: action.into(),
            });
        }
        if line.is_element() {
            return self.run_element(c, &line);
        }
        if matches!(&line, Line::Release { key } if key == "all") {
            if self.cfg.mode == Mode::DryRun {
                return Ok(json!({ "via": "dry-run", "planned": ["release all"] }));
            }
            // The brain's own `release all` ends a drag where the pointer is.
            let released = self.release(false);
            return Ok(json!({ "via": "hid-events", "released": released }));
        }
        if let Line::Open { target } = &line {
            return self.open(target);
        }
        let mapping = if plan::needs_mapping(&line) {
            let seq = c.frame_seq.or(c.seq).ok_or("no_frame_mapping")?;
            let mapping = self
                .frames
                .iter()
                .find(|(s, _)| *s == seq)
                .map(|(_, m)| *m)
                .ok_or("no_frame_mapping")?;
            Some(mapping)
        } else {
            None
        };
        let events = match mapping {
            Some(mapping) => plan::plan(&line, &mapping)?,
            None => plan::plan_unmapped(&line)?,
        };
        if self.cfg.mode == Mode::DryRun {
            let planned: Vec<String> = events.iter().map(ToString::to_string).collect();
            return Ok(json!({ "via": "dry-run", "planned": planned }));
        }
        // Fail closed: typing into a password field needs the user's yes on
        // this very line, whatever the brain could name. Nothing is typed;
        // the brain asks and sends the line again with `confirmed`.
        // Return submits the field and Space presses what has focus, so they
        // need the yes too; text that leaves the field with Tab and goes on
        // lands in a field this read never saw, so it needs one whatever the
        // focus (found in review).
        // On a frame this client no longer holds (or none named), those
        // lines stay refused even with the yes, as before keys and text ran
        // without their frame: credentials are only typed against the frame
        // the user saw. Keys and text into any other field still run.
        let frame_retained = c
            .frame_seq
            .or(c.seq)
            .is_some_and(|seq| self.frames.iter().any(|(s, _)| *s == seq));
        if mapping.is_none()
            && !frame_retained
            && (leaves_field_then_types(&line) || (into_focused_field(&line) && self.types_into_secure()))
        {
            return Err("no_frame_mapping".into());
        }
        if c.confirmed != Some(true)
            && (leaves_field_then_types(&line) || (into_focused_field(&line) && self.types_into_secure()))
        {
            return Err(privacy::SECURE_FIELD.into());
        }
        self.undo_check(c, &line)?;
        let via = self.post(&c.cmd_id, &events, target)?;
        if !matches!(
            line,
            Line::Move { .. } | Line::Release { .. } | Line::Scroll { dx: 0, dy: 0, .. }
        ) {
            self.record_action();
        }
        match line {
            Line::Click { x, y, .. } | Line::Double { x, y } => {
                self.clicked = Some(((x, y), mapping.expect("click requires a frame mapping")));
                self.secure_focus = false;
            }
            _ => {}
        }
        Ok(json!({ "via": via }))
    }

    fn post(
        &mut self,
        cmd_id: &str,
        events: &[plan::PlannedEvent],
        target: Option<TargetBinding>,
    ) -> Result<&'static str, String> {
        self.posted = true;
        self.b.input.post(events, self.cfg.mode, target).inspect_err(|e| {
            // Part of the events may have gone out: let go of anything
            // the agent still holds before reporting the failure.
            let released = self.release_input();
            if !released.is_empty() {
                self.log.push(format!("released after a failed post: {released:?}"));
            }
            if self.cfg.platform.as_deref() == Some("windows")
                && self.cfg.mode == Mode::Background
                && e == "off_target_window"
                && let Some(hint) = refusal_hint(events)
            {
                self.refusals.push(InputRefusal {
                    cmd_id: cmd_id.to_string(),
                    hint,
                });
            }
        })
    }

    /// Whether keys would land in a password field of the bound target: the
    /// last element line focused one, it has keyboard focus, or the last
    /// click landed in one. Reads roles, frames and focus only (no value).
    /// Fails closed: a read that fails (a timeout, a dead bus) or no frame
    /// to read it for counts as a password field. Without a target nothing
    /// is read (no other app's tree): Background needs a target, and this
    /// client refuses Drive, so it counts as one too.
    fn types_into_secure(&mut self) -> bool {
        if self.secure_focus {
            return true;
        }
        let Some(target) = self.binding() else {
            return true;
        };
        let (clicked, m) = match self.clicked {
            Some((p, m)) => (Some(p), m),
            None => match self.frames.back() {
                Some((_, m)) => (None, *m),
                None => return true,
            },
        };
        match self.read_tree(target, m.region, m.frame) {
            Ok(tree) => privacy::types_into_secure(&tree, target, clicked),
            Err(e) => {
                self.log
                    .push(format!("focus read failed, counted as a password field: {e}"));
                true
            }
        }
    }

    /// Let go of every key and button the agent holds (drive mode), as a stop
    /// does: a held mouse button goes back to where it went down first.
    /// Returns the names released; a failure is logged, never fatal.
    pub fn release_input(&mut self) -> Vec<String> {
        self.release(true)
    }

    fn release(&mut self, back: bool) -> Vec<String> {
        if self.cfg.mode.posts_nothing() {
            return Vec::new();
        }
        let res = if back {
            self.b.input.let_go()
        } else {
            self.b.input.release_all()
        };
        match res {
            Ok(names) => names,
            Err(e) => {
                self.log.push(format!("release failed: {e}"));
                Vec::new()
            }
        }
    }

    /// The OS user-input monitor, polled between brain messages and before
    /// every command.
    pub fn set_user_monitor(&mut self, monitor: UserMonitor) {
        self.monitor = Some(monitor);
    }

    pub fn set_away_source(&mut self, away: Option<AwaySource>, go_on: Option<ContinueSource>) {
        self.away_source = away;
        self.continue_source = go_on;
    }

    pub(crate) fn away(&self) -> bool {
        self.away
    }

    /// Notice a lock, a user switch and the user's Continue. A session with no
    /// Continue button (a command line, an undo of its own) stops instead.
    fn poll_away(&mut self) -> Result<Decision, String> {
        let away = self.away_source.as_mut().is_some_and(|a| a());
        // Taken also while away, and lost: only a press after the lock counts.
        let go_on = self.continue_source.as_mut().is_some_and(|c| c());
        if self.stopped || self.session.is_none() {
            return Ok(Decision::Ignore);
        }
        if away == self.away {
            if go_on && self.paused && !away {
                self.paused = false;
                self.look_again = true;
                self.send(ev::TASK_CONTINUE, &json!({}))?;
            }
            return Ok(Decision::Ignore);
        }
        self.away = away;
        self.send(ev::SCREEN_LOCK, &ScreenLock { locked: away })?;
        if !away {
            return Ok(Decision::Ignore);
        }
        if self.continue_source.is_none() {
            self.locked_out = true;
            return self.kill();
        }
        self.wake = None;
        let at = self.now();
        self.finished.extend(self.queue.drain(..).map(|c| CommandResult {
            cmd_id: c.cmd_id,
            ok: false,
            at,
            error: Some(HELD_AWAY.into()),
            observed: None,
            undo: None,
        }));
        self.release_input();
        // No answer: the brain takes the question back and asks it again.
        for (confirm_id, _) in std::mem::take(&mut self.pending) {
            self.notify(UiEvent::ConfirmClosed {
                confirm_id,
                approved: false,
                reason: "locked",
            });
        }
        self.send_results()?;
        Ok(Decision::Interrupt)
    }

    /// Feed everything the user did since the last poll to the session.
    /// Returns the strongest decision (KillAll over Interrupt over Ignore).
    pub fn poll_user(&mut self) -> Result<Decision, String> {
        let events = match self.monitor.as_mut() {
            Some(m) => m(),
            None => Vec::new(),
        };
        let mut strongest = Decision::Ignore;
        for e in events {
            match self.on_user_event(e)? {
                Decision::KillAll => strongest = Decision::KillAll,
                Decision::Interrupt if strongest == Decision::Ignore => strongest = Decision::Interrupt,
                _ => {}
            }
        }
        // Last: a stop pressed right before the lock is still a stop.
        match self.poll_away()? {
            Decision::Ignore => Ok(strongest),
            d if strongest == Decision::Ignore => Ok(d),
            _ => Ok(strongest),
        }
    }

    /// `open "name"`: this client has no launcher yet (OPA-oth-4). It says so in
    /// every mode, a dry run too: a plan it can't carry out would mislead.
    fn open(&self, name: &str) -> Result<Value, String> {
        if privacy::is_never_touch(name, "") {
            return Err(privacy::never_touch_error().into());
        }
        Err("open_unsupported".into())
    }

    fn run_element(&mut self, c: &WireCommand, line: &Line) -> Result<Value, String> {
        let target = self.binding().ok_or("no_target_app")?;
        let r = c.element.as_ref().ok_or("bad_command: element line without a table")?;
        let n = match line {
            Line::PressElement { n } | Line::TypeElement { n, .. } | Line::FocusElement { n } => *n,
            _ => unreachable!(),
        };
        if n != r.n {
            return Err("bad_command: element id differs from the table reference".into());
        }
        let (_, table) = self.tables.iter().find(|(t, _)| *t == r.table).ok_or("stale_target")?;
        let el = table.iter().find(|e| e.n == Some(n)).cloned().ok_or("stale_target")?;
        // Re-read: the element must still be there with the same role, name and frame.
        let m = self.frames.back().map(|(_, m)| *m).ok_or("no_frame_mapping")?;
        let tree = self.read_tree(target, m.region, m.frame)?;
        let (now, _) = privacy::element_table(&tree, target, m.frame);
        let same = |e: &AxElement| {
            e.role == el.role
                && (
                    e.title.as_ref(),
                    e.label.as_ref(),
                    e.placeholder.as_ref(),
                    e.id.as_ref(),
                ) == (
                    el.title.as_ref(),
                    el.label.as_ref(),
                    el.placeholder.as_ref(),
                    el.id.as_ref(),
                )
                && (e.x - el.x).abs() <= 1
                && (e.y - el.y).abs() <= 1
                && (e.w - el.w).abs() <= 1
                && (e.h - el.h).abs() <= 1
        };
        let current = now.into_iter().find(same).ok_or("stale_target")?;
        let action = match line {
            Line::PressElement { .. } => AxAction::Press,
            Line::FocusElement { .. } => AxAction::Focus,
            Line::TypeElement { text, .. } => AxAction::Insert(text.clone()),
            _ => unreachable!(),
        };
        if current.enabled == Some(false) && action != AxAction::Focus {
            return Err("element_disabled".into());
        }
        // Background mode must not steal foreground focus (#747): a Focus
        // action (or Press on a text field, which focuses) is refused
        // recoverably so the planner can use coordinates or ask for Drive.
        // Dry-run above already planned it without posting anything.
        // A password row: every element line on it would focus it (`type #N`
        // focuses it before the keys), so in Background it is refused here,
        // before the `secure_field` check, whether or not the line carries the
        // yes: the user is never asked for a line that cannot run.
        let secure_row = current.role == privacy::SECURE_ROLE;
        if self.cfg.mode == Mode::Background && secure_row {
            return Err(privacy::SECURE_BACKGROUND_FOCUS.into());
        }
        if self.cfg.mode == Mode::Background
            && (matches!(action, AxAction::Focus)
                || (matches!(action, AxAction::Press)
                    && matches!(current.role.as_str(), "field" | "combobox" | "document")))
        {
            return Err(
                "background_focus: focusing would steal the foreground in Background mode; use coordinates or Drive mode"
                    .into(),
            );
        }
        let read_back = json!({ "role": current.role, "title": current.title, "label": current.label });
        if self.cfg.mode == Mode::DryRun {
            let verb = match action {
                AxAction::Press => "press",
                AxAction::Focus => "focus",
                AxAction::Insert(_) => "insert",
            };
            return Ok(json!({ "via": "dry-run", "planned": [format!("ax {verb} #{n}")], "element": read_back }));
        }
        self.undo_check(c, line)?;
        // Focus moves to this element (or stays where it was if acting fails).
        self.clicked = None;
        let secure = current.role == privacy::SECURE_ROLE;
        if secure && let AxAction::Insert(text) = &action {
            // Never typed into without the user's yes on this line. With it:
            // AX focus, then the keys (a password field's value is never read
            // or set through accessibility).
            if c.confirmed != Some(true) {
                return Err(privacy::SECURE_FIELD.into());
            }
            self.posted = true;
            self.b.ax.act(target, &current, &AxAction::Focus)?;
            self.secure_focus = true;
            let events = plan::plan(&Line::Type { text: text.clone() }, &m)?;
            let via = self.post(&c.cmd_id, &events, Some(target))?;
            self.record_action();
            return Ok(json!({ "via": via, "element": read_back }));
        }
        self.posted = true;
        let via = self.b.ax.act(target, &current, &action)?;
        self.secure_focus = secure;
        self.record_action();
        Ok(json!({ "via": via, "element": read_back }))
    }

    /// Feed one user input event from the OS monitor. Esc twice stops the
    /// session for good; other user input NACKs what is in flight.
    ///
    /// Takeover follows the macOS client: it applies while commands are in
    /// flight or the agent holds a key or button, and not in background or
    /// guide mode (the user keeps working elsewhere there) or dry-run,
    /// which posts nothing (freefall 2178). In Drive it also
    /// applies while the planner thinks, and ends the run: a batch that was
    /// already on its way must not act after the user took the mouse. Only an
    /// open confirmation is exempt, since the user answers it with their own
    /// mouse or keyboard. Esc twice applies in every mode. All let go of
    /// whatever the agent holds.
    pub fn on_user_event(&mut self, e: UserEvent) -> Result<Decision, String> {
        let interrupts = matches!(self.cfg.mode, Mode::Drive);
        let busy = (self.driving && self.pending.is_empty())
            || (interrupts && (!self.queue.is_empty() || !self.b.input.held().is_empty()));
        let d = self.arbiter.observe(e, busy);
        let scope = match d {
            Decision::Ignore => return Ok(d),
            Decision::Interrupt => {
                if self.driving {
                    self.stopped = true;
                    self.deny_pending()?;
                    self.notify(UiEvent::Stopped);
                }
                NackScope::UserInput
            }
            Decision::KillAll => return self.kill(),
        };
        self.nack(scope)?;
        Ok(d)
    }

    fn kill(&mut self) -> Result<Decision, String> {
        self.stopped = true;
        self.deny_pending()?;
        self.notify(UiEvent::Stopped);
        self.nack(NackScope::Escape)?;
        Ok(Decision::KillAll)
    }

    fn nack(&mut self, scope: NackScope) -> Result<(), String> {
        let released = self.release_input();
        self.wake = None;
        let cmd_ids: Vec<String> = self.queue.drain(..).map(|c| c.cmd_id).collect();
        let at = self.now();
        self.finished.extend(cmd_ids.iter().map(|id| CommandResult {
            cmd_id: id.clone(),
            ok: false,
            at,
            error: Some("bad_command: interrupted by the user".into()),
            observed: None,
            undo: None,
        }));
        let nack = InputNack {
            scope,
            cmd_ids,
            released,
        };
        self.send(ev::INPUT_NACK, &nack)?;
        self.send_results()
    }

    /// `client.state` with the pointer and held keys. `frontmost` is the
    /// frontmost app instance; only the target's name is ever sent.
    pub fn send_state(
        &mut self,
        held: Vec<String>,
        pointer: Point,
        frontmost: Option<TargetBinding>,
    ) -> Result<(), String> {
        let state = ClientState {
            held,
            frontmost_app: privacy::frontmost_for_wire(frontmost, &self.cfg.scope),
            pointer,
            drive_consent: (self.cfg.mode == Mode::Drive).then_some(self.cfg.drive_consent),
            ax_focus: self.reported_focus.clone(),
            frames_held: self.held_no_window.then(|| HELD_NO_WINDOW.into()),
        };
        self.send(ev::CLIENT_STATE, &state)
    }

    /// Tell the brain what has keyboard focus in the bound target, read from
    /// the tree of the frame just captured: `client.state` `ax_focus` with the
    /// element's role and name, never its value, and `after_cmd`, the last
    /// command run before the read (the brain ignores a report older than a
    /// line that may have moved focus). Sent when it changed, and once more
    /// on the first frame `FOCUS_SETTLE` after the last command: the brain
    /// does not count a report that arrives sooner after a line that may have
    /// moved focus, and would never get a later one. Without it the
    /// gate cannot tell what Space or Return would press, so every typed
    /// space asked and a headless client refused it (public #3003, #1966).
    /// A report without `ax_focus` (nothing of the target has focus) clears
    /// the brain's last one. The pointer is not tracked here: it is sent as
    /// (0, 0), which the brain does not read (a request's pointer comes with
    /// the request).
    fn report_focus(&mut self, tree: &[AxNode], target: TargetBinding) -> Result<(), String> {
        let focus = privacy::focused_element(tree, target).map(|(role, title)| AxFocus {
            role,
            title,
            context: None,
            after_cmd: self.last_ran.clone(),
            bundle: None,
        });
        let settled = self.last_ran_at.is_none_or(|t| t.elapsed() >= FOCUS_SETTLE);
        let resend = !self.focus_settled && settled && focus.is_some();
        if self.reported_focus == focus && !resend {
            return Ok(());
        }
        self.reported_focus = focus;
        self.focus_settled = settled;
        let held = self.b.input.held();
        self.send_state(held, Point { x: 0.0, y: 0.0 }, None)
    }

    /// The CLI prints these once at exit, after releasing input.
    pub fn refusal_hints(&self) -> impl Iterator<Item = String> + '_ {
        self.refusals.iter().map(|r| format!("{}: {}", r.cmd_id, r.hint))
    }
}

/// Exit, an error or a panic: never leave a key or button down.
impl<T: Transport> Drop for Client<T> {
    fn drop(&mut self) {
        let _ = self.release_input();
    }
}

/// The pixel box a drawing covers (a point's ring included).
fn draw_bounds(d: &lines::Draw) -> [i64; 4] {
    use lines::Draw;
    match d {
        Draw::Circle { x, y, r, .. } => [x - r, y - r, 2 * r, 2 * r],
        Draw::Arrow { x1, y1, x2, y2, .. } => {
            let (x, y) = ((*x1).min(*x2), (*y1).min(*y2));
            [x, y, (x1 - x2).abs().max(1), (y1 - y2).abs().max(1)]
        }
        Draw::Highlight { x, y, w, h, .. } => [*x, *y, *w, *h],
        Draw::Point { x, y, .. } => [x - 22, y - 22, 44, 44],
        Draw::Clear => [0, 0, 0, 0],
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_refusal_hint_needs_one_unambiguous_input_family() {
        use crate::lines::parse;
        use crate::plan::plan;
        let m = Mapping {
            region: [0.0, 0.0, 10.0, 10.0],
            frame: [10, 10],
        };
        let planned = |l: &str| plan(&parse(l).unwrap(), &m).unwrap();
        assert_eq!(refusal_hint(&planned("click 1 1")), Some(POINTER_REFUSAL_HINT));
        assert_eq!(refusal_hint(&planned(r#"type "x""#)), Some(KEYBOARD_REFUSAL_HINT));
        assert_eq!(refusal_hint(&planned("press a")), Some(KEYBOARD_REFUSAL_HINT));
        assert_eq!(refusal_hint(&planned("wait 10")), None, "sleeps only");
        assert_eq!(refusal_hint(&[]), None, "nothing to post");
        let mixed = [planned("click 1 1"), planned("press a")].concat();
        assert_eq!(refusal_hint(&mixed), None, "both families: no guess");
    }

    // Public #3210: Client::start never panics on its deadline arithmetic.
    fn client(token: Option<&str>) -> (Client<crate::transport::MemTransport>, crate::transport::MemTransport) {
        let (transport, brain) = crate::transport::mem_pair();
        let (backends, _) = crate::fakes::backends(None);
        let mut cfg = ClientConfig::new("openpa-test/0.1");
        cfg.owner_token = token.map(str::to_string);
        (Client::new(cfg, transport, backends), brain)
    }

    fn created(brain: &mut crate::transport::MemTransport) {
        let body = json!({"session": "s_1", "brain": "test"});
        brain
            .send_text(encode(ev::SESSION_CREATED, Some("s_1"), 0.0, 1, &body))
            .unwrap();
    }

    #[test]
    fn start_with_the_longest_timeout_does_not_overflow() {
        let (mut c, mut brain) = client(None);
        created(&mut brain);
        let got = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| c.start(Duration::MAX)));
        assert!(got.is_ok(), "start panicked on Duration::MAX");
        assert_eq!(got.unwrap().unwrap().session, "s_1");
    }

    #[test]
    fn start_with_a_passed_deadline_returns_an_error() {
        for token in [None, Some("t0ken")] {
            let (mut c, _brain) = client(token);
            let got = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| c.start(Duration::ZERO)));
            let err = got.expect("start panicked").expect_err("no session.created arrived");
            assert!(err.contains("no session.created"), "{err}");
        }
    }

    #[test]
    fn start_with_a_silent_brain_returns_an_error_after_its_timeout() {
        let (mut c, _brain) = client(None);
        let t0 = Instant::now();
        let err = c.start(Duration::from_millis(30)).expect_err("nothing was sent");
        assert!(err.contains("no session.created"), "{err}");
        assert!(t0.elapsed() < Duration::from_secs(5));
    }

    // Undo at the session's level; the reading and writing itself is tested
    // in undo_tests.rs, the whole way through the brain in brain_e2e.rs.
    mod undo {
        use super::*;
        use crate::fakes::{self, FakeHandles};
        use crate::privacy::{AxNode, CaptureScope};
        use crate::runner::FAKE_TARGET;
        use crate::transport::{Incoming, MemTransport};

        fn field(title: &str, value: &str, secure: bool) -> AxNode {
            AxNode {
                role: "field".into(),
                title: Some(title.into()),
                value: Some(value.into()),
                enabled: true,
                focused: true,
                secure,
                owner: Some(FAKE_TARGET),
                rect: [100, 200, 200, 30],
                ..Default::default()
            }
        }

        fn app(control: AxNode) -> (Client<MemTransport>, MemTransport, FakeHandles) {
            let (transport, brain) = crate::transport::mem_pair();
            let (backends, h) = fakes::backends(Some(FAKE_TARGET));
            *h.ax_live.borrow_mut() = true;
            *h.tree.borrow_mut() = vec![AxNode {
                role: "window".into(),
                title: Some("Form".into()),
                enabled: true,
                owner: Some(FAKE_TARGET),
                rect: [100, 100, 800, 500],
                children: vec![control],
                ..Default::default()
            }];
            let mut cfg = ClientConfig::new("openpa-test/0.1");
            cfg.mode = Mode::Background;
            cfg.undo = true;
            cfg.scope = CaptureScope::Private {
                display: 1,
                binding: FAKE_TARGET,
                name: "FixtureApp".into(),
            };
            let mut c = Client::new(cfg, transport, backends);
            c.undo_on = true;
            (c, brain, h)
        }

        fn next(brain: &mut MemTransport, kind: &str) -> Value {
            loop {
                match brain.recv(Duration::from_millis(100)).unwrap() {
                    Some(Incoming::Text(t)) => {
                        let v: Value = serde_json::from_str(&t).unwrap();
                        if v["type"] == kind {
                            return v["data"].clone();
                        }
                    }
                    Some(_) => {}
                    None => panic!("no {kind}"),
                }
            }
        }

        fn event(kind: &str, data: Value) -> BrainEvent {
            let env = json!({"type": kind, "id": "e", "session": "s_1", "ts": 1.0, "data": data});
            BrainEvent::parse(&env.to_string()).unwrap()
        }

        fn typing(seq: u32) -> Value {
            json!({"cmd_id": "c1", "line": "type \"x\"", "mode": "background", "frame_seq": seq, "journal_id": "j1"})
        }

        fn prepare(c: &mut Client<MemTransport>, brain: &mut MemTransport) -> Value {
            let ask = json!({"id": "j1", "cmd": {"cmd_id": "c1", "line": "type \"x\"", "mode": "background"}});
            c.handle(&event(ev::UNDO_PREPARE, ask)).unwrap();
            next(brain, ev::UNDO_PREPARED)
        }

        #[test]
        fn a_line_whose_field_changed_since_it_was_read_is_not_run() {
            let (mut c, mut brain, h) = app(field("Title", "Dear ", false));
            assert!(c.capture_once().unwrap());
            let read = prepare(&mut c, &mut brain);
            assert_eq!(
                (read["restorable"].clone(), read["before"].clone()),
                (json!(true), json!("Dear "))
            );
            h.tree.borrow_mut()[0].children[0].value = Some("Dear Bob".into());
            let seq = c.frames.back().unwrap().0;
            c.handle(&event(ev::COMMANDS, json!({"cmds": [typing(seq)]}))).unwrap();
            let r = next(&mut brain, ev::COMMAND_RESULTS)["results"][0].clone();
            assert_eq!(
                (r["ok"].clone(), r["error"].clone()),
                (json!(false), json!("stale_target"))
            );
            assert_eq!(r["undo"]["outcome"], "failed", "{r}");
            assert!(h.posted.borrow().is_empty());
        }

        #[test]
        fn a_password_is_not_read_and_not_undoable() {
            let (mut c, mut brain, _h) = app(field("PIN", "secret", true));
            let read = prepare(&mut c, &mut brain);
            assert_eq!(read["restorable"], false);
            assert!(!read.to_string().contains("secret"), "{read}");
        }

        #[test]
        fn esc_twice_stops_an_undo_before_the_next_write() {
            let (mut c, mut brain, h) = app(field("Title", "Dear ", false));
            let read = prepare(&mut c, &mut brain);
            let mut keys = Some([1.0, 1.2].map(|t| UserEvent {
                kind: crate::safety::UserEventKind::KeyDown { escape: true },
                tag: 0,
                t,
            }));
            c.set_user_monitor(Box::new(move || keys.take().map(|k| k.to_vec()).unwrap_or_default()));
            let ask = json!({"id": "j1", "target": read["target"], "kind": "text", "expect": "Dear ", "value": "old"});
            c.handle(&event(ev::UNDO_RESTORE, ask.clone())).unwrap();
            assert_eq!(next(&mut brain, ev::UNDO_RESTORED)["outcome"], "failed");
            assert_eq!(h.tree.borrow()[0].children[0].value.as_deref(), Some("Dear "));
            assert!(c.stopped());
            // And nothing after it.
            c.handle(&event(ev::UNDO_RESTORE, ask)).unwrap();
            assert_eq!(next(&mut brain, ev::UNDO_RESTORED)["outcome"], "failed");
        }

        #[test]
        fn without_the_owner_token_nothing_is_offered_and_nothing_answered() {
            let (mut c, mut brain, h) = app(field("Title", "Dear ", false));
            c.undo_on = false;
            created(&mut brain);
            c.start(Duration::from_secs(1)).unwrap();
            let create = next(&mut brain, "session.create");
            assert!(
                !create["capabilities"].to_string().contains(UNDO_CAPABILITY),
                "{create}"
            );
            let target = json!({"pid": 4242, "started": 1.0, "app": "FixtureApp", "bundle": "fixtureapp.exe",
                "window": "Form", "role": "field", "label": "Title", "identifier": "", "path": ""});
            let ask = json!({"id": "j1", "target": target, "kind": "text", "expect": "Dear ", "value": "old"});
            c.handle(&event(ev::UNDO_RESTORE, ask)).unwrap();
            assert!(brain.recv(Duration::from_millis(30)).unwrap().is_none());
            assert_eq!(h.tree.borrow()[0].children[0].value.as_deref(), Some("Dear "));
        }
    }
}
