//! Runs the existing `openpa-client-core` session for the app: one task at a
//! time, on its own thread, against the brain, with the OS backend (or the
//! fakes).
//!
//! Stop reuses the client's own kill path: it injects Esc twice into the
//! session's user-input monitor, so held input is released and the task ends
//! exactly as if the user had pressed Esc twice.
//!
//! Drive mode runs only with the user's consent (`set_drive_consent`, from
//! Settings); without it the bridge refuses it, as the headless clients do.

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Condvar, Mutex, MutexGuard};
use std::time::Duration;

use openpa_client_core::consent;
use openpa_client_core::protocol::undo::By;
use openpa_client_core::protocol::{HeardStatus, HoldState, Mode, SpeechHeard};
use openpa_client_core::runner::{self, Args, UiHooks, UndoAsk, UndoError};
use openpa_client_core::safety::{UserEvent, UserEventKind};
use openpa_client_core::session::UserMonitor;
use openpa_client_core::ui::{AudioMsg, CompanionState, ConfirmAnswer, UiEvent};
use serde::Serialize;

use crate::os::{AppEntry, BackendFactory};
use crate::overlay::{OverlayModel, QUESTION_STAYS, QuestionView};
use crate::owner::OwnerToken;
use crate::receipts::{Asking, Pressed, ReceiptsModel};

pub const MODES: [Mode; 4] = [Mode::DryRun, Mode::Background, Mode::Guide, Mode::Drive];
/// The id of the confirm pill's consent question (a confirmation of the brain has its own).
pub const CONSENT_ID: &str = "consent";
const CONSENT_WAIT: Duration = Duration::from_secs(120);
const MAX_LINES: usize = 500;
/// The longest an undo may go without its report (as the Mac app).
const UNDO_WAIT: Duration = Duration::from_secs(90);
const MAX_TASKS: usize = 50;
const MAX_TEXT: usize = 4000;

/// A refusal with a stable code the UI translates; `detail` is English text
/// from the core, shown small under the translated line.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct AppError {
    pub code: &'static str,
    pub detail: Option<String>,
}

impl AppError {
    fn new(code: &'static str) -> Self {
        AppError { code, detail: None }
    }
    fn with(code: &'static str, detail: impl Into<String>) -> Self {
        AppError {
            code,
            detail: Some(detail.into()),
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum TaskState {
    Running,
    Done,
    Stopped,
    Failed,
}

#[derive(Debug, Clone, Serialize)]
pub struct TaskInfo {
    pub id: u64,
    pub text: String,
    pub mode: &'static str,
    /// The app a Private mode task is bound to (as the user typed or picked it).
    pub app: Option<String>,
    pub state: TaskState,
    pub lines: Vec<String>,
    pub error: Option<String>,
    /// What push to talk heard. Unless its status is `run`, nothing ran.
    pub heard: Option<SpeechHeard>,
    /// What the brain said about its AI before it began (it may run out).
    pub notice: Option<String>,
    /// The screen was locked while it ran: it waits for the user's Continue.
    pub paused: bool,
}

impl TaskInfo {
    /// The words wait for the user: cut short, or not sure.
    pub fn waits_for_words(&self) -> bool {
        self.heard.as_ref().is_some_and(|h| h.status != HeardStatus::Run)
    }

    /// The words only sounded like an undo. Most of the time they were not
    /// one, so nothing opens and the keyboard stays where it is.
    pub fn asks_quietly(&self) -> bool {
        self.heard.as_ref().is_some_and(SpeechHeard::asks_quietly)
    }
}

/// Where task changes go (the Tauri shell emits them to the window).
pub trait EventSink: Send + Sync + 'static {
    fn task_changed(&self, task: &TaskInfo);
    /// The overlay or confirm pill changed (a new snapshot).
    fn overlay_changed(&self, _model: &OverlayModel) {}
    /// The receipt window changed (a new snapshot).
    fn receipts_changed(&self, _model: &ReceiptsModel) {}
    /// The display the pointer is on (x, y, width, height), and where on it
    /// the pointer is, 0 to 1 each way.
    fn pointer(&self) -> Option<([f64; 4], [f64; 2])> {
        None
    }
    /// The undo shortcut has something to show: the receipt gets the keyboard.
    fn receipt_asks(&self) {}
    /// The agent said something (spoken replies, when on).
    fn said(&self, _text: &str) {}
    /// Esc twice or Stop: anything being spoken must stop.
    fn speech_stop(&self) {}
}

pub struct NullSink;
impl EventSink for NullSink {
    fn task_changed(&self, _: &TaskInfo) {}
}

#[derive(Debug, Clone)]
pub struct BridgeConfig {
    pub brain_url: String,
    /// Longest a task may run, in seconds.
    pub seconds: u64,
    /// Drive mode may be offered at all. The shell keeps it off until Drive
    /// has been checked on a real Windows desktop (see its DRIVE_VERIFIED);
    /// the user's consent is still needed on top.
    pub drive_available: bool,
}

struct Shared {
    tasks: Vec<TaskInfo>,
    // Only explicit continuations inherit this in-memory thread.
    thread: Vec<String>,
    context_start: u64,
    stop: Option<Arc<AtomicBool>>,
    next_id: u64,
    overlay: OverlayModel,
    /// Counts the quiet questions, so a timer closes only its own.
    questions: u64,
    receipts: ReceiptsModel,
    /// Answers from the pill, drained by the session.
    answers: Vec<ConfirmAnswer>,
    /// Push-to-talk audio for the running voice task, drained by its session.
    audio: Vec<AudioMsg>,
    /// A voice task is waiting for audio (the key is, or was, held).
    voice: bool,
    /// The user pressed Continue; the running task takes it.
    go_on: bool,
    /// The user allowed Drive mode (Settings). Off by default and revocable.
    drive_consent: bool,
    /// The token of the brain this app started (None: someone else's brain).
    owner: Option<OwnerToken>,
    /// The app starts its own brain: without its token nothing begins, so no
    /// other program on its port gets the screen or the voice.
    own_only: bool,
    /// The brain is being started again: nothing begins until it is back.
    held: bool,
    /// Where the brain really is when the launcher moved it off a busy port.
    brain_url: Option<String>,
}

#[derive(Clone)]
pub struct Bridge {
    cfg: BridgeConfig,
    factory: Arc<dyn BackendFactory>,
    sink: Arc<dyn EventSink>,
    shared: Arc<Mutex<Shared>>,
    idle: Arc<Condvar>,
    /// The brain the user started and said yes to, until this app quits.
    other_brain: consent::AllowedBrain,
}

impl Bridge {
    pub fn new(cfg: BridgeConfig, factory: Arc<dyn BackendFactory>, sink: Arc<dyn EventSink>) -> Self {
        Bridge {
            cfg,
            factory,
            sink,
            idle: Arc::new(Condvar::new()),
            other_brain: Default::default(),
            shared: Arc::new(Mutex::new(Shared {
                tasks: Vec::new(),
                thread: Vec::new(),
                context_start: 1,
                stop: None,
                next_id: 1,
                overlay: OverlayModel::default(),
                questions: 0,
                receipts: ReceiptsModel::default(),
                answers: Vec::new(),
                audio: Vec::new(),
                voice: false,
                go_on: false,
                drive_consent: false,
                owner: None,
                own_only: true,
                held: false,
                brain_url: None,
            })),
        }
    }

    pub fn tasks(&self) -> Vec<TaskInfo> {
        self.shared.lock().unwrap().tasks.clone()
    }

    /// Drive mode uses the real pointer and keyboard. It runs only while the
    /// user's consent is on; turning it off stops a Drive task at once.
    pub fn set_drive_consent(&self, on: bool) {
        let stop = {
            let mut s = self.shared.lock().unwrap();
            s.drive_consent = on && self.cfg.drive_available;
            let driving = s
                .tasks
                .iter()
                .any(|t| t.state == TaskState::Running && t.mode == "drive");
            (!on && driving).then(|| s.stop.clone()).flatten()
        };
        if let Some(flag) = stop {
            flag.store(true, Ordering::SeqCst);
        }
    }

    /// The brain's current URL (the launcher moves it when another program holds the port).
    pub fn set_brain_url(&self, url: &str) {
        self.shared.lock().unwrap().brain_url = Some(url.to_string());
    }

    /// The owner token of the brain this app started. Sessions present its
    /// proof; Drive mode needs it (the brain honours Drive consent only from
    /// the app that started it).
    pub fn set_owner(&self, token: Option<OwnerToken>) {
        let changed = {
            let mut s = self.shared.lock().unwrap();
            let on = token.is_some();
            s.owner = token;
            let changed = s.receipts.available != on;
            s.receipts.available = on;
            s.receipts.rev += changed as u64;
            changed
        };
        if changed {
            self.emit_receipts();
        }
    }

    /// Off only when the user turned "Start the brain automatically" off.
    pub fn set_own_only(&self, on: bool) {
        self.shared.lock().unwrap().own_only = on;
    }

    /// Keep tasks and undos from starting, so the brain can be started again.
    /// False while one runs: the brain is never taken away under it.
    pub fn hold(&self) -> bool {
        let mut s = self.shared.lock().unwrap();
        if s.stop.is_some() || s.held {
            return false;
        }
        s.held = true;
        true
    }

    pub fn release(&self) {
        self.shared.lock().unwrap().held = false;
    }

    pub fn receipts(&self) -> ReceiptsModel {
        self.shared.lock().unwrap().receipts.clone()
    }

    /// Open or put away the receipt window. It opens only with something to show.
    pub fn show_receipt(&self, on: bool) {
        self.shared.lock().unwrap().receipts.set_visible(on);
        self.emit_receipts();
    }

    /// The undo shortcut. It shows what the last task changed, with the
    /// keyboard on it, and undoes nothing, however often it is pressed.
    pub fn press_undo_shortcut(&self) {
        self.close_question(None);
        let pressed = {
            let mut s = self.shared.lock().unwrap();
            let busy = s.stop.is_some() || s.held;
            s.receipts.press(busy)
        };
        match pressed {
            Pressed::Nothing => {}
            Pressed::Focus => {
                self.emit_receipts();
                self.sink.receipt_asks();
            }
            // It only listens, so a task may start meanwhile; that ends it.
            Pressed::Look => {
                let this = self.clone();
                std::thread::spawn(move || {
                    let found = match this.undo_session(&UndoAsk::Preview, &Arc::new(AtomicBool::new(false))) {
                        Ok(()) => this.receipts().asking.is_some(),
                        Err(e) => {
                            let told = this.shared.lock().unwrap().receipts.nothing_to_show(e);
                            this.emit_receipts();
                            told
                        }
                    };
                    if found {
                        this.sink.receipt_asks();
                    }
                });
            }
        }
    }

    /// The undo shortcut that works now, as the user reads it.
    pub fn set_undo_keys(&self, keys: Option<String>) {
        {
            let mut s = self.shared.lock().unwrap();
            s.receipts.keys = keys;
            s.receipts.rev += 1;
        }
        self.emit_receipts();
    }

    /// The receipt lost the keyboard: what it asked is over.
    pub fn receipt_left(&self) {
        if self.receipts().asking == Some(Asking::Shown) {
            self.show_receipt(false);
        }
    }

    /// The user's own undo buttons. `action` is a fixed word; which task it is
    /// about comes from what is shown, never from the page.
    pub fn undo(&self, action: &str) -> Result<(), AppError> {
        if action == "again" {
            return self.start_again();
        }
        let (ask, stop) = {
            let mut s = self.shared.lock().unwrap();
            let m = &s.receipts;
            let cut_off = m.interrupted.first().map(|r| r.task.clone());
            let ask = match action {
                "last" if m.can_undo_last() => Some(UndoAsk::Last),
                "all" if m.can_undo() => m.receipt.as_ref().map(|r| UndoAsk::Task(r.task.clone())),
                "asked" if m.can_confirm() => m.receipt.as_ref().map(|r| UndoAsk::Asked(r.task.clone())),
                "interrupted" => cut_off.map(UndoAsk::Task),
                "keep" => cut_off.map(UndoAsk::Keep),
                "demo" => Some(UndoAsk::Demo),
                _ => None,
            };
            let ask = ask.ok_or_else(|| AppError::new("generic"))?;
            if s.owner.is_none() {
                return Err(AppError::new("undo_unavailable"));
            }
            if s.held {
                return Err(AppError::new("restarting"));
            }
            // One session at a time acts: a task and an undo never overlap.
            if s.stop.is_some() {
                return Err(AppError::new("busy"));
            }
            let stop = Arc::new(AtomicBool::new(false));
            s.stop = Some(stop.clone());
            s.answers.clear();
            s.receipts.begin(&ask, action == "interrupted");
            (ask, stop)
        };
        self.emit_receipts();
        let this = self.clone();
        std::thread::spawn(move || {
            let result = this.undo_session(&ask, &stop);
            let asked;
            {
                let mut s = this.shared.lock().unwrap();
                s.receipts.end(&ask, result);
                s.stop = None;
                this.idle.notify_all();
                asked = s.overlay.confirm.take().is_some(); // the connection dropped under its question
                s.overlay.rev += asked as u64;
            }
            if asked {
                this.emit_overlay();
            }
            this.emit_receipts();
        });
        Ok(())
    }

    /// "Start again" on the first cut-off task: its own words, in the mode and
    /// app it ran in, as a task of its own. The brain has the last word.
    fn start_again(&self) -> Result<(), AppError> {
        let r = self.receipts().can_start_again().cloned();
        let r = r.ok_or_else(|| AppError::new("generic"))?;
        let place = r.again_in.ok_or_else(|| AppError::new("generic"))?;
        let private = (place.mode == "background").then_some(place.app.as_str());
        self.start_with(Some(&r.request), &place.mode, private, None, Some(r.task))?;
        Ok(())
    }

    /// Stop a running undo (Esc twice, as the client sees it). What went back
    /// before that stays back.
    pub fn stop_undo(&self) {
        let s = self.shared.lock().unwrap();
        if let (Some(_), Some(flag)) = (s.receipts.working, &s.stop) {
            flag.store(true, Ordering::SeqCst);
        }
    }

    /// Ask a brain that just started whether a crash cut a task off. Blocks for
    /// a moment; it only listens, so a task may start meanwhile.
    pub fn look_for_interrupted(&self) {
        if let Err(e) = self.undo_session(&UndoAsk::Recover, &Arc::new(AtomicBool::new(false))) {
            eprintln!("undo: no look for cut-off tasks: {e:?}");
        }
    }

    fn undo_session(&self, ask: &UndoAsk, stop: &Arc<AtomicBool>) -> Result<(), UndoError> {
        // A dry run, so no line of the brain could act; only undo.restore writes.
        let mut prepared = self.factory.build(Mode::DryRun, None).map_err(UndoError::Unavailable)?;
        prepared.hooks.user_events = with_stop(prepared.hooks.user_events, stop.clone());
        let (owner, brain) = self.owner_and_brain();
        prepared.hooks.owner_token = owner;
        let observer = self.clone();
        // An old change is asked about once more, on the confirm pill.
        let answers = matches!(ask, UndoAsk::Asked(_)).then(|| {
            let me = self.clone();
            Box::new(move || std::mem::take(&mut me.shared.lock().unwrap().answers)) as _
        });
        runner::run_undo(
            &self.factory.client_name(),
            &brain,
            prepared.backends,
            prepared.hooks,
            UiHooks {
                observer: Some(Box::new(move |e: UiEvent| {
                    if matches!(e, UiEvent::Confirm { .. } | UiEvent::ConfirmClosed { .. }) {
                        {
                            let mut s = observer.shared.lock().unwrap();
                            s.overlay.apply(&e);
                            // No task runs: the companion has nothing to say.
                            s.overlay.state = CompanionState::Idle;
                        }
                        observer.emit_overlay();
                    }
                    observer.receipt_event(&e);
                })),
                answers,
                ..Default::default()
            },
            ask.clone(),
            UNDO_WAIT,
        )
    }

    fn owner_and_brain(&self) -> (Option<String>, String) {
        let s = self.shared.lock().unwrap();
        (
            s.owner.as_ref().map(|t| t.expose().to_string()),
            s.brain_url.clone().unwrap_or_else(|| self.cfg.brain_url.clone()),
        )
    }

    fn receipt_event(&self, e: &UiEvent) {
        if self.shared.lock().unwrap().receipts.apply(e) {
            self.emit_receipts();
        }
    }

    fn emit_receipts(&self) {
        let m = self.receipts();
        self.sink.receipts_changed(&m);
    }

    /// Don't carry earlier exchanges to a newly selected model or provider.
    pub fn forget_context(&self) {
        let mut s = self.shared.lock().unwrap();
        s.context_start = s.next_id;
        s.thread.clear();
    }

    pub fn overlay(&self) -> OverlayModel {
        self.shared.lock().unwrap().overlay.clone()
    }

    /// Running apps for the Private mode picker.
    pub fn list_apps(&self) -> Result<Vec<AppEntry>, AppError> {
        self.factory.list_apps().map_err(|e| AppError::with("backend", e))
    }

    /// The user's answer from the confirm pill. Only an open confirmation
    /// takes it; the session ignores an id it does not know.
    pub fn answer_confirm(&self, confirm_id: &str, approved: bool, by: By) {
        self.shared.lock().unwrap().answers.push(ConfirmAnswer {
            confirm_id: confirm_id.to_string(),
            approved,
            by,
        });
    }

    /// Start a task. Returns its id at once; progress arrives through the sink.
    /// `private` binds the task to one app (Private mode).
    pub fn ask(&self, text: &str, mode: &str, private: Option<&str>) -> Result<u64, AppError> {
        let text = text.trim();
        if text.is_empty() {
            return Err(AppError::new("empty"));
        }
        self.start(Some(text), mode, private, None)
    }

    pub fn follow_up(&self, text: &str, mode: &str, private: Option<&str>, previous: u64) -> Result<u64, AppError> {
        if text.trim().is_empty() {
            return Err(AppError::new("empty"));
        }
        self.start(Some(text), mode, private, Some(previous))
    }

    /// The user edited or confirmed what push to talk heard as task `id`. What
    /// those words started is stopped first. Nothing of them is passed on.
    pub fn correct_heard(&self, text: &str, mode: &str, private: Option<&str>, id: u64) -> Result<u64, AppError> {
        if text.trim().is_empty() {
            return Err(AppError::new("empty"));
        }
        {
            let s = self.shared.lock().unwrap();
            let matches = |t: &TaskInfo| t.id == id && t.heard.is_some();
            if !s.tasks.last().is_some_and(matches) {
                return Err(AppError::new("follow_up"));
            }
            drop(self.hand_over(s, matches)?);
        }
        self.start(Some(text), mode, private, None)
    }

    /// Stop the running task and wait until its worker let go of the keys, the
    /// pointer and any question. Only the successor of the task that `matches`
    /// may do this, and never to an undo.
    fn hand_over<'a>(
        &self,
        mut s: MutexGuard<'a, Shared>,
        matches: impl Fn(&TaskInfo) -> bool,
    ) -> Result<MutexGuard<'a, Shared>, AppError> {
        if s.receipts.working.is_some() {
            return Err(AppError::new("busy")); // a correction never cuts an undo short
        }
        if let Some(flag) = &s.stop {
            flag.store(true, Ordering::SeqCst);
            (s, _) = self
                .idle
                .wait_timeout_while(s, Duration::from_secs(3), |s| {
                    s.stop.is_some() && s.tasks.last().is_some_and(&matches)
                })
                .unwrap();
            if s.stop.is_some() {
                return Err(AppError::new("busy"));
            }
        }
        Ok(s)
    }

    /// The talk key went down: start a voice task. The session connects now;
    /// audio follows through [`Bridge::voice_chunk`] and [`Bridge::voice_end`].
    pub fn voice_begin(&self, mode: &str, private: Option<&str>) -> Result<u64, AppError> {
        self.start(None, mode, private, None)
    }

    /// 24 kHz mono PCM16 little endian from the microphone. Dropped unless a voice task runs.
    pub fn voice_chunk(&self, pcm: Vec<u8>) {
        let mut s = self.shared.lock().unwrap();
        if s.voice {
            s.audio.push(AudioMsg::Chunk(pcm));
        }
    }

    /// The talk key came up: the brain transcribes what it was sent.
    /// `clipped`: the recording was cut, so the brain asks first.
    pub fn voice_end(&self, clipped: bool) {
        let mut s = self.shared.lock().unwrap();
        if s.voice {
            s.audio.push(AudioMsg::End { clipped });
            s.voice = false;
        }
    }

    pub(crate) fn start(
        &self,
        text: Option<&str>,
        mode: &str,
        private: Option<&str>,
        previous: Option<u64>,
    ) -> Result<u64, AppError> {
        self.start_with(text, mode, private, previous, None)
    }

    fn start_with(
        &self,
        text: Option<&str>,
        mode: &str,
        private: Option<&str>,
        previous: Option<u64>,
        again: Option<String>,
    ) -> Result<u64, AppError> {
        let private = private.map(str::trim);
        if private == Some("") || (mode == "background" && private.is_none()) {
            return Err(AppError::new("pick_app"));
        }
        if private.is_some_and(|p| p.chars().count() > 100 || p.chars().any(char::is_control)) {
            return Err(AppError::with("generic", "bad app name"));
        }
        if private.is_some_and(|p| openpa_client_core::privacy::is_never_touch(p, "")) {
            return Err(AppError::new(openpa_client_core::privacy::never_touch_error()));
        }
        let text = text.map(str::trim);
        if text.is_some_and(|t| t.chars().count() > MAX_TEXT) {
            return Err(AppError::with("generic", "request too long"));
        }
        let mode = Mode::parse(mode).ok_or_else(|| AppError::with("generic", "unknown mode"))?;
        if mode == Mode::Drive && !self.cfg.drive_available {
            return Err(AppError::new("drive_unavailable"));
        }
        let (id, stop, context) = {
            let mut s = self.shared.lock().unwrap();
            if s.held {
                return Err(AppError::new("restarting"));
            }
            if s.own_only && s.owner.is_none() {
                return Err(AppError::new("own_brain"));
            }
            if mode == Mode::Drive && !s.drive_consent {
                return Err(AppError::new("drive_gated"));
            }
            if mode == Mode::Drive && s.owner.is_none() {
                return Err(AppError::new("drive_owner"));
            }
            let context = if let Some(previous) = previous {
                let matches = |t: &TaskInfo| {
                    t.id == previous && t.mode == mode.as_str() && t.app.as_deref() == private && !t.text.is_empty()
                };
                if previous < s.context_start || !s.tasks.last().is_some_and(matches) {
                    return Err(AppError::new("follow_up"));
                }
                s = self.hand_over(s, matches)?;
                // The wait released the lock. Permission can change mid-handoff.
                if previous < s.context_start {
                    return Err(AppError::new("follow_up"));
                }
                if s.own_only && s.owner.is_none() {
                    return Err(AppError::new("own_brain"));
                }
                if mode == Mode::Drive && !s.drive_consent {
                    return Err(AppError::new("drive_gated"));
                }
                if mode == Mode::Drive && s.owner.is_none() {
                    return Err(AppError::new("drive_owner"));
                }
                let task = s
                    .tasks
                    .last()
                    .filter(|t| matches(t))
                    .ok_or_else(|| AppError::new("follow_up"))?;
                let request: String = task.text.chars().take(300).collect();
                let reply: String = s.overlay.say.as_deref().unwrap_or("").chars().take(300).collect();
                let turn = format!("Request ({:?}): {request}\nAssistant reply: {reply}", task.state);
                s.thread.push(turn);
                if s.thread.len() > 3 {
                    s.thread.remove(0);
                }
                Some(s.thread.join("\n"))
            } else {
                if s.stop.is_some() {
                    return Err(AppError::new("busy"));
                }
                s.thread.clear();
                None
            };
            let id = s.next_id;
            s.next_id += 1;
            let stop = Arc::new(AtomicBool::new(false));
            s.stop = Some(stop.clone());
            s.tasks.push(TaskInfo {
                id,
                text: text.unwrap_or_default().to_string(),
                mode: mode.as_str(),
                app: private.map(str::to_string),
                state: TaskState::Running,
                lines: Vec::new(),
                error: None,
                heard: None,
                notice: None,
                paused: false,
            });
            if s.tasks.len() > MAX_TASKS {
                s.tasks.remove(0);
            }
            s.overlay.begin_task();
            s.receipts.task_started();
            if let Some(task) = &again {
                s.receipts.starting(task);
            }
            s.answers.clear();
            s.audio.clear();
            s.go_on = false;
            s.voice = text.is_none();
            (id, stop, context)
        };
        self.emit(id);
        self.emit_overlay();
        self.emit_receipts();
        let this = self.clone();
        let text = text.map(str::to_string);
        let private = private.map(str::to_string);
        std::thread::spawn(move || this.run(id, text, mode, private, stop, context, again));
        Ok(id)
    }

    /// Ask the running task to stop (Esc twice, as the client sees it).
    pub fn stop(&self, id: u64) -> bool {
        let s = self.shared.lock().unwrap();
        let running = s.tasks.iter().any(|t| t.id == id && t.state == TaskState::Running);
        match (&s.stop, running) {
            (Some(flag), true) => {
                flag.store(true, Ordering::SeqCst);
                true
            }
            _ => false,
        }
    }

    /// The user's Continue for a task that waits since the screen was locked.
    pub fn go_on(&self, id: u64) -> bool {
        let mut s = self.shared.lock().unwrap();
        let paused = s
            .tasks
            .iter()
            .any(|t| t.id == id && t.state == TaskState::Running && t.paused);
        s.go_on |= paused;
        paused
    }

    fn update(&self, id: u64, f: impl FnOnce(&mut TaskInfo)) {
        {
            let mut s = self.shared.lock().unwrap();
            if let Some(t) = s.tasks.iter_mut().find(|t| t.id == id) {
                f(t);
            }
        }
        self.emit(id);
    }

    fn emit(&self, id: u64) {
        let task = self.shared.lock().unwrap().tasks.iter().find(|t| t.id == id).cloned();
        if let Some(t) = task {
            self.sink.task_changed(&t);
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn run(
        &self,
        id: u64,
        text: Option<String>,
        mode: Mode,
        private: Option<String>,
        stop: Arc<AtomicBool>,
        context: Option<String>,
        again: Option<String>,
    ) {
        let result = self.run_session(id, text.as_deref(), mode, private.as_deref(), &stop, context, again);
        {
            let mut s = self.shared.lock().unwrap();
            let stopped = stop.load(Ordering::SeqCst);
            // The brain marks failed tasks stopped after explaining why.
            let result = match (result, &s.overlay.error) {
                (Err(reason), Some(detail)) if reason == "task stopped" => Err(detail.clone()),
                (result, _) => result,
            };
            let t = s.tasks.iter_mut().find(|t| t.id == id).expect("running task");
            match (&result, stopped) {
                (_, true) => t.state = TaskState::Stopped,
                (Ok(()), _) => t.state = TaskState::Done,
                (Err(e), _) if e == "task stopped" => t.state = TaskState::Stopped,
                (Err(e), _) => {
                    t.state = TaskState::Failed;
                    t.error = Some(e.clone());
                }
            }
            t.paused = false;
            s.receipts.started(result.as_ref().err().filter(|_| !stopped).cloned());
            s.stop = None;
            self.idle.notify_all();
            s.voice = false;
            s.audio.clear();
            let (state, error) = match (&result, stopped) {
                (_, true) => (CompanionState::Paused, None),
                (Ok(()), _) => (CompanionState::Done, None),
                (Err(e), _) if e == "task stopped" => (CompanionState::Paused, None),
                (Err(e), _) => (CompanionState::Error, Some(e.clone())),
            };
            // A question is not a stopped task: only its few words show.
            let asks = s.overlay.question.is_some();
            s.overlay
                .end_task(if asks { CompanionState::Idle } else { state }, error);
        }
        self.emit(id);
        self.emit_overlay();
        self.emit_receipts();
    }

    /// "Undo that?" beside the pointer. It goes away by itself; never over a
    /// question the user has to answer.
    fn ask_quietly(&self, text: &str) {
        let place = self.sink.pointer();
        let mut s = self.shared.lock().unwrap();
        if s.overlay.confirm.is_some() {
            return;
        }
        s.questions += 1;
        let mine = s.questions;
        if let Some((display, _)) = place {
            s.overlay.display = Some(display);
        }
        s.overlay.question = Some(QuestionView {
            text: text.into(),
            keys: s.receipts.keys.clone().filter(|_| text.starts_with("undo")),
            at: place.map(|(_, at)| at),
        });
        let this = self.clone();
        std::thread::spawn(move || {
            std::thread::sleep(QUESTION_STAYS);
            this.close_question(Some(mine));
        });
    }

    /// `only`: that question, not one that came after it.
    fn close_question(&self, only: Option<u64>) {
        {
            let mut s = self.shared.lock().unwrap();
            if s.overlay.question.is_none() || only.is_some_and(|n| n != s.questions) {
                return;
            }
            s.overlay.question = None;
            s.overlay.rev += 1;
        }
        self.emit_overlay();
    }

    /// The consent question of a real run, shown on the confirm pill. Enter (a
    /// yes) comes back for Now, `n` for Cancel; no answer in two minutes, or a
    /// Stop, is no answer at all (the run then sends no frame). `idle` keeps
    /// the session's connection alive while the question is open.
    fn ask_consent(&self, question: &str, voice: bool, idle: &mut dyn FnMut()) -> Option<String> {
        let shown = question
            .split(" No screen is sent before you accept.")
            .next()
            .unwrap_or(question)
            .chars()
            .take(700)
            .collect::<String>()
            + if voice {
                " This request also sends what you say."
            } else {
                ""
            };
        {
            let mut s = self.shared.lock().unwrap();
            s.answers.retain(|a| a.confirm_id != CONSENT_ID);
            s.overlay.apply(&UiEvent::Confirm {
                confirm_id: CONSENT_ID.into(),
                summary: shown,
                countdown_s: CONSENT_WAIT.as_secs_f64(),
                exact: None,
            });
        }
        self.emit_overlay();
        let end = std::time::Instant::now() + CONSENT_WAIT;
        let answer = loop {
            {
                let mut s = self.shared.lock().unwrap();
                if let Some(i) = s.answers.iter().position(|a| a.confirm_id == CONSENT_ID) {
                    break Some(s.answers.remove(i).approved);
                }
                if s.stop.as_ref().is_some_and(|f| f.load(Ordering::SeqCst)) {
                    break None;
                }
            }
            if std::time::Instant::now() >= end {
                break None;
            }
            idle();
            std::thread::sleep(Duration::from_millis(100));
        };
        self.shared.lock().unwrap().overlay.apply(&UiEvent::ConfirmClosed {
            confirm_id: CONSENT_ID.into(),
            approved: answer == Some(true),
            reason: if answer.is_some() { "answered" } else { "timeout" },
        });
        self.emit_overlay();
        answer.map(|yes| if yes { "y\n".to_string() } else { "n\n".to_string() })
    }

    fn name_voice_task(&self, id: u64, title: &str) {
        let named = {
            let mut s = self.shared.lock().unwrap();
            s.tasks
                .iter_mut()
                .find(|t| t.id == id && t.text.is_empty())
                .map(|t| t.text = title.to_string())
                .is_some()
        };
        if named {
            self.emit(id);
        }
    }

    fn emit_overlay(&self) {
        let m = self.shared.lock().unwrap().overlay.clone();
        self.sink.overlay_changed(&m);
    }

    #[allow(clippy::too_many_arguments)]
    fn run_session(
        &self,
        id: u64,
        text: Option<&str>,
        mode: Mode,
        private: Option<&str>,
        stop: &Arc<AtomicBool>,
        context: Option<String>,
        again: Option<String>,
    ) -> Result<(), String> {
        let mut prepared = self.factory.build(mode, private)?;
        prepared.hooks.user_events = with_stop(prepared.hooks.user_events, stop.clone());
        // The brain this app started proves its token before anything is sent
        // (the client core's owner handshake); any other brain is named unverified.
        let (owner, brain) = self.owner_and_brain();
        prepared.hooks.owner_token = owner;
        // Real runs: the client core asks who receives the screen before the first frame and
        // keeps the answer in ~/.openpa/client-consent.json, as the command-line clients do.
        // Here the question goes to the confirm pill and the answer comes back from it.
        if self.factory.label() != "fake" {
            let me = self.clone();
            let voice = text.is_none();
            let gate = consent::Gate::new(
                consent::default_path(),
                false,
                Box::new(move |question: &str, idle: &mut dyn FnMut()| me.ask_consent(question, voice, idle)),
            );
            let factory = self.factory.clone();
            let which = Box::new(move |sockets| factory.which_program(sockets));
            prepared.hooks.consent = Some(gate.once_per_program(which, self.other_brain.clone()));
        }
        let args = Args {
            brain,
            text: text.map(str::to_string),
            mode,
            private: private.map(str::to_string),
            fake: false,
            seconds: self.cfg.seconds,
            yes: false,
            allow_other_brain: false,
        };
        let name = self.factory.client_name();
        let this = self.clone();
        let observer = self.clone();
        let stopped = stop.clone();
        let answers = self.clone();
        let ui = UiHooks {
            follow_up: context,
            again,
            undo: true,
            heard: true,
            notices: true,
            observer: Some(Box::new(move |e: UiEvent| {
                match &e {
                    UiEvent::Say { text, .. } => observer.sink.said(text),
                    UiEvent::Stopped => {
                        stopped.store(true, Ordering::SeqCst);
                        observer.sink.speech_stop();
                    }
                    // A spoken request has no text until the brain has heard it.
                    UiEvent::Heard { heard } => observer.update(id, |t| {
                        t.text = heard.text.clone();
                        t.heard = Some(heard.clone());
                    }),
                    UiEvent::Notice { message } => observer.update(id, |t| t.notice = Some(message.clone())),
                    UiEvent::Hold { state } => observer.update(id, |t| t.paused = *state == HoldState::Paused),
                    UiEvent::Task { title, .. } => observer.name_voice_task(id, title),
                    _ => {}
                }
                observer.receipt_event(&e);
                observer.shared.lock().unwrap().overlay.apply(&e);
                if let UiEvent::Heard { heard } = &e
                    && heard.asks_quietly()
                {
                    observer.ask_quietly(&heard.text);
                }
                observer.emit_overlay();
            })),
            answers: Some(Box::new(move || {
                std::mem::take(&mut answers.shared.lock().unwrap().answers)
            })),
            go_on: Some(Box::new({
                let me = self.clone();
                move || std::mem::take(&mut me.shared.lock().unwrap().go_on)
            })),
            drive_consent: mode == Mode::Drive && self.shared.lock().unwrap().drive_consent,
            audio: text.is_none().then(|| {
                let audio = self.clone();
                Box::new(move || std::mem::take(&mut audio.shared.lock().unwrap().audio)) as _
            }),
        };
        runner::run_with_ui(&name, &args, prepared.backends, prepared.hooks, ui, move |line| {
            this.update(id, |t| {
                t.lines.push(line);
                if t.lines.len() > MAX_LINES {
                    t.lines.remove(0);
                }
            })
        })
    }
}

/// Wrap the OS monitor: once `stop` is set, report Esc twice (once).
fn with_stop(mut inner: UserMonitor, stop: Arc<AtomicBool>) -> UserMonitor {
    let mut sent = false;
    Box::new(move || {
        let mut events = inner();
        if stop.load(Ordering::SeqCst) && !sent {
            sent = true;
            for t in [0.0, 0.1] {
                events.push(UserEvent {
                    kind: UserEventKind::KeyDown { escape: true },
                    tag: 0,
                    t,
                });
            }
        }
        events
    })
}

/// How long the UI waits for a finished task in tests.
pub const TEST_WAIT: Duration = Duration::from_secs(30);

#[cfg(test)]
mod tests {
    use super::*;
    use crate::os::FakeFactory;
    use std::sync::Mutex as M;

    #[derive(Default)]
    struct Rec(M<Vec<TaskInfo>>);
    impl EventSink for Rec {
        fn task_changed(&self, t: &TaskInfo) {
            self.0.lock().unwrap().push(t.clone());
        }
    }

    fn bridge(url: &str) -> (Bridge, Arc<Rec>) {
        let rec = Arc::new(Rec::default());
        let b = Bridge::new(
            BridgeConfig {
                brain_url: url.into(),
                seconds: 5,
                drive_available: true,
            },
            Arc::new(FakeFactory),
            rec.clone(),
        );
        b.set_own_only(false); // a brain the user started
        (b, rec)
    }

    /// Whatever answers on the port: no task and no microphone without the
    /// token of the brain this app started. Also when that brain has stopped
    /// or crashed and another program took its port (OPA-sec-54).
    #[test]
    fn nothing_starts_without_our_own_brain() {
        let port = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
        port.set_nonblocking(true).unwrap();
        let (b, _) = bridge(&format!("ws://{}/v1/session", port.local_addr().unwrap()));
        b.set_own_only(true);
        assert_eq!(b.ask("hello", "dry-run", None).unwrap_err().code, "own_brain");
        assert_eq!(b.voice_begin("dry-run", None).unwrap_err().code, "own_brain");
        assert!(b.tasks().is_empty());
        assert!(port.accept().is_err(), "nothing connected to it");
    }

    /// OPA-sec-82: Continue counts for the running task that waits, once.
    #[test]
    fn continue_is_for_a_paused_running_task_only() {
        let quiet = std::net::TcpListener::bind("127.0.0.1:0").unwrap(); // never answers
        let (b, _) = bridge(&format!("ws://{}/v1/session", quiet.local_addr().unwrap()));
        let id = b.ask("hello", "dry-run", None).unwrap();
        assert!(!b.go_on(id), "nothing waits");
        b.update(id, |t| t.paused = true);
        assert!(!b.go_on(id + 1) && !b.shared.lock().unwrap().go_on);
        assert!(b.go_on(id) && b.shared.lock().unwrap().go_on);
        b.stop(id);
        wait_not_running(&b, id);
        assert!(!b.go_on(id) && !b.tasks()[0].paused);
    }

    #[test]
    fn the_brain_is_not_taken_away_under_a_task_and_no_task_starts_without_it() {
        let quiet = std::net::TcpListener::bind("127.0.0.1:0").unwrap(); // never answers
        let (b, _) = bridge(&format!("ws://{}/v1/session", quiet.local_addr().unwrap()));
        let id = b.ask("hello", "dry-run", None).unwrap();
        assert!(!b.hold(), "a task runs");
        b.stop(id);
        wait_not_running(&b, id);
        assert!(b.hold());
        assert_eq!(b.ask("hello", "dry-run", None).unwrap_err().code, "restarting");
        b.set_owner(Some(OwnerToken::from_string("t")));
        assert_eq!(b.undo("demo").unwrap_err().code, "restarting");
        b.release();
        assert!(b.ask("hello", "dry-run", None).is_ok());
    }

    /// The card's buttons, through the gate that reads their answer.
    #[test]
    fn the_cards_yes_is_a_yes_and_its_no_is_a_no() {
        for yes in [true, false] {
            let (b, _) = bridge("ws://127.0.0.1:1/v1/session");
            let click = b.clone();
            let clicker = std::thread::spawn(move || {
                while !click.shared.lock().unwrap().overlay.confirm.is_some() {
                    std::thread::sleep(Duration::from_millis(5));
                }
                click.answer_confirm(CONSENT_ID, yes, By::Click);
            });
            let ask = Box::new(move |q: &str, idle: &mut dyn FnMut()| b.ask_consent(q, false, idle));
            let mut gate = consent::Gate::new(None, false, ask);
            let sent = gate.check(&["Google".to_string()], &mut |_| {}, &mut || {});
            assert_eq!(sent.is_ok(), yes, "{sent:?}");
            clicker.join().unwrap();
        }
    }

    fn wait_not_running(b: &Bridge, id: u64) -> TaskInfo {
        let end = std::time::Instant::now() + TEST_WAIT;
        loop {
            let t = b.tasks().into_iter().find(|t| t.id == id).unwrap();
            if t.state != TaskState::Running || std::time::Instant::now() > end {
                return t;
            }
            std::thread::sleep(Duration::from_millis(20));
        }
    }

    #[test]
    fn drive_is_refused_until_the_user_consents_and_again_after_revoking() {
        let (b, _) = bridge("ws://127.0.0.1:1/v1/session");
        assert_eq!(b.ask("do it", "drive", None).unwrap_err().code, "drive_gated");
        b.set_drive_consent(true);
        assert_eq!(
            b.ask("do it", "drive", None).unwrap_err().code,
            "drive_owner",
            "the brain honours Drive only from the app that started it"
        );
        b.set_owner(Some(OwnerToken::from_string("t")));
        let id = b.ask("do it", "drive", None).unwrap();
        wait_not_running(&b, id);
        b.set_drive_consent(false);
        assert_eq!(b.ask("do it", "drive", None).unwrap_err().code, "drive_gated");
        assert!(MODES.contains(&Mode::Drive), "still listed for the UI");
    }

    #[test]
    fn drive_stays_locked_where_it_is_not_available_whatever_the_consent() {
        let b = Bridge::new(
            BridgeConfig {
                brain_url: "ws://127.0.0.1:1/v1/session".into(),
                seconds: 5,
                drive_available: false,
            },
            Arc::new(FakeFactory),
            Arc::new(NullSink),
        );
        b.set_drive_consent(true);
        b.set_owner(Some(OwnerToken::from_string("t")));
        assert_eq!(b.ask("do it", "drive", None).unwrap_err().code, "drive_unavailable");
        assert_eq!(b.voice_begin("drive", None).unwrap_err().code, "drive_unavailable");
        assert!(b.tasks().is_empty());
    }

    #[test]
    fn bad_input_is_refused_before_any_session() {
        let (b, _) = bridge("ws://127.0.0.1:1/v1/session");
        assert_eq!(b.ask("   ", "dry-run", None).unwrap_err().code, "empty");
        assert_eq!(b.ask("x", "guide", Some(" ")).unwrap_err().code, "pick_app");
        assert_eq!(b.voice_begin("background", None).unwrap_err().code, "pick_app");
        assert_eq!(b.voice_begin("dry-run", Some("")).unwrap_err().code, "pick_app");
        assert_eq!(b.ask("x", "warp", None).unwrap_err().code, "generic");
        assert_eq!(
            b.ask(&"x".repeat(MAX_TEXT + 1), "dry-run", None).unwrap_err().code,
            "generic"
        );
        assert!(b.tasks().is_empty());
    }

    #[test]
    fn a_task_with_no_brain_fails_with_the_reason_and_frees_the_slot() {
        // Port 1 on loopback: nothing listens.
        let (b, rec) = bridge("ws://127.0.0.1:1/v1/session");
        let id = b.ask("hello", "dry-run", None).unwrap();
        let t = wait_not_running(&b, id);
        assert_eq!(t.state, TaskState::Failed);
        assert!(t.error.unwrap().contains("cannot reach the brain"));
        assert!(rec.0.lock().unwrap().len() >= 2, "started and finished events");
        // The slot is free again.
        assert!(b.ask("again", "guide", None).is_ok());
    }

    #[test]
    fn follow_up_is_bound_to_the_latest_task_and_scope() {
        let (b, _) = bridge("ws://10.0.0.2:8765/v1/session");
        let id = b.ask("hello", "guide", Some("Editor")).unwrap();
        wait_not_running(&b, id);
        for (mode, app, parent) in [
            ("guide", None, id),
            ("dry-run", Some("Editor"), id),
            ("guide", Some("Editor"), id + 1),
        ] {
            assert_eq!(b.follow_up("more", mode, app, parent).unwrap_err().code, "follow_up");
        }
        let next = b.follow_up("more", "guide", Some("Editor"), id).unwrap();
        wait_not_running(&b, next);
        b.forget_context();
        assert_eq!(
            b.follow_up("again", "guide", Some("Editor"), next).unwrap_err().code,
            "follow_up"
        );
    }

    #[test]
    fn a_non_loopback_brain_never_connects() {
        let (b, _) = bridge("ws://10.0.0.2:8765/v1/session");
        let id = b.ask("hello", "dry-run", None).unwrap();
        let t = wait_not_running(&b, id);
        assert_eq!(t.state, TaskState::Failed);
        assert!(t.error.unwrap().contains("loopback"));
    }

    #[test]
    fn stop_injects_esc_twice_once() {
        let stop = Arc::new(AtomicBool::new(false));
        let mut m = with_stop(Box::new(Vec::new), stop.clone());
        assert!(m().is_empty());
        stop.store(true, Ordering::SeqCst);
        let ev = m();
        assert_eq!(ev.len(), 2);
        assert!(
            ev.iter()
                .all(|e| matches!(e.kind, UserEventKind::KeyDown { escape: true }))
        );
        assert!(m().is_empty(), "only once");
    }

    #[test]
    fn stopping_an_unknown_or_finished_task_does_nothing() {
        let (b, _) = bridge("ws://127.0.0.1:1/v1/session");
        assert!(!b.stop(99));
        let id = b.ask("hello", "dry-run", None).unwrap();
        wait_not_running(&b, id);
        assert!(!b.stop(id));
    }
}
