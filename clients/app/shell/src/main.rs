//! Open PA desktop app shell (Tauri 2). Based on Freefall PR #1706 by
//! sathvik3115 and PR #1979 by sricharan1710 (MIT).
//!
//! A tray / menu-bar item opens a popover window (ask field, mode switch,
//! task list with Stop, brain status line). Everything else is in
//! `openpa-app-core`: the brain launcher, the session bridge (the existing
//! `openpa-client-core` session with the OS backend), key storage and i18n.
//!
//! `--fake` runs with the fake backends and an in-memory key store: nothing
//! on this machine is captured or touched and the OS credential store is not
//! read. Windows and macOS behaviour of this shell is not verified.

// A release build is a windowed program: no console window on Windows.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod ai_list;
mod extra;
mod system;

use std::sync::atomic::{AtomicBool, AtomicU64};
use std::sync::{Arc, Mutex};

use openpa_app_core::ai::Ai;
use openpa_app_core::away::{self, AwayNotice};
use openpa_app_core::brain::{self, BrainManager, BrainStatus};
use openpa_app_core::bridge::{AppError, Bridge, BridgeConfig, EventSink, MODES, TaskInfo};
use openpa_app_core::forget;
use openpa_app_core::history::History;
use openpa_app_core::hotkey::HotkeySupport;
use openpa_app_core::i18n::{self, Lang};
use openpa_app_core::instance;
use openpa_app_core::keys::{KeyStore, Secret};
use openpa_app_core::mic;
use openpa_app_core::onboarding::Flow;
use openpa_app_core::os::AppEntry;
use openpa_app_core::os::{BackendFactory, FakeFactory, OsFactory};
use openpa_app_core::overlay::{OverlayModel, card_place};
use openpa_app_core::receipts::{Blocked, ReceiptsModel};
use openpa_app_core::settings::SettingsStore;
use openpa_app_core::speech::{self, Voice};
use openpa_app_core::voice::Ptt;
use openpa_client_core::protocol::DEFAULT_BRAIN_URL;
use openpa_client_core::protocol::undo::By;
use openpa_client_core::settings_link::SettingsLink;
use openpa_client_core::ui::CompanionState;
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Emitter, Manager, RunEvent, State, WindowEvent};

const POPOVER: &str = "popover";
const OVERLAY: &str = "overlay";
const PILL: &str = "pill";
const RECEIPT: &str = "receipt";
const OVERVIEW: &str = "overview";
/// Logical size of the confirm pill window until its page says how high it is.
const PILL_SIZE: (f64, f64) = (460.0, 200.0);
/// Logical width of the receipt window, with room for the paper's shadow.
const RECEIPT_WIDTH: f64 = 372.0;
/// How long the pill must be up before a yes counts, as on the Mac: a click
/// meant for the app under it must not approve anything (OPA-win-8).
const APPROVE_SETTLE: std::time::Duration = std::time::Duration::from_secs(1);
/// Logical width of the bar (the popover); its height follows the content.
const BAR_WIDTH: f64 = 640.0;
/// When the bar last hid because it lost focus: a tray click that caused the
/// blur must not show it again at once.
static BLUR_HIDDEN: Mutex<Option<std::time::Instant>> = Mutex::new(None);
/// How long a finished task's companion and drawings stay before the overlay hides.
const LINGER: std::time::Duration = std::time::Duration::from_secs(6);
/// A task may run this long (seconds) before the client gives up. The brain's
/// own limits (120 s, its turns and tokens) end a run first and say why; this
/// only bounds a brain that stopped answering. Time spent waiting for the
/// user's answer to a confirmation does not count.
const TASK_SECONDS: u64 = 150;
/// Drive mode moves the real pointer and keyboard and has never run on a real
/// Windows desktop. It stays locked, whatever the settings file says, until
/// that check is done; then this becomes true and the user's consent decides.
pub(crate) const DRIVE_VERIFIED: bool = false;

pub(crate) struct App {
    lang: Lang,
    pub(crate) fake: bool,
    pub(crate) brain: Mutex<BrainManager>,
    pub(crate) bridge: Bridge,
    pub(crate) keys: KeyStore,
    /// The user's AI list, and the connection it comes over.
    pub(crate) ai: Ai,
    pub(crate) link: Mutex<Option<SettingsLink>>,
    /// Which connection counts; an older one is over.
    pub(crate) link_serial: AtomicU64,
    pub(crate) settings: SettingsStore,
    pub(crate) history: History,
    pub(crate) ptt: Arc<Ptt>,
    pub(crate) voice: Arc<Voice>,
    pub(crate) away: Arc<AwayNotice>,
    pub(crate) mic_label: &'static str,
    /// The popover's mode and app, for the talk key.
    pub(crate) context: Mutex<(String, Option<String>)>,
    pub(crate) hotkey: Mutex<HotkeySupport>,
    pub(crate) undo_hotkey: Mutex<HotkeySupport>,
    pub(crate) cancel_install: Mutex<Option<Arc<AtomicBool>>>,
    pub(crate) flow: Mutex<Option<Flow>>,
    /// The open confirmation and since when it shows.
    asked: Mutex<Option<(String, std::time::Instant)>>,
}

struct Sink {
    app: AppHandle,
    settings: SettingsStore,
    history: History,
    voice: Arc<Voice>,
    away: Arc<AwayNotice>,
}

impl Sink {
    /// A restart of the brain that waited for a task or an undo.
    fn settle(&self) {
        if let Some(app) = self.app.try_state::<Arc<App>>() {
            ai_list::settle(&self.app, app.inner());
        }
    }
}

impl EventSink for Sink {
    fn task_changed(&self, task: &TaskInfo) {
        if task.state != openpa_app_core::bridge::TaskState::Running
            && let Some(app) = self.app.try_state::<Arc<App>>()
            && (task.state != openpa_app_core::bridge::TaskState::Done || !app.ptt.live())
        {
            app.ptt.abort_task(task.id);
        }
        self.history.record(task);
        self.away.task(task);
        let _ = self.app.emit_to(POPOVER, "task-changed", task);
        if task.state != openpa_app_core::bridge::TaskState::Running {
            self.settle();
        }
        // Words nobody is sure of wait in the bar for Enter.
        if task.waits_for_words() && !task.asks_quietly() && task.state == openpa_app_core::bridge::TaskState::Stopped {
            let app = self.app.clone();
            let _ = self.app.run_on_main_thread(move || show_popover(&app));
        }
    }

    fn said(&self, text: &str) {
        // Don't let a spoken reply become the next voice command.
        if self.app.try_state::<Arc<App>>().is_some_and(|app| app.ptt.live()) {
            return;
        }
        let s = self.settings.get();
        if let Err(e) = self.voice.said(s.voice_on, s.voice_rate, text) {
            eprintln!("spoken reply: {e}");
        }
    }

    fn speech_stop(&self) {
        self.voice.stop();
    }

    fn receipts_changed(&self, m: &ReceiptsModel) {
        let _ = self.app.emit_to(RECEIPT, "receipts-model", m);
        let _ = self.app.emit_to(POPOVER, "receipts-model", m); // the first-run demo page
        let _ = self.app.emit_to(OVERVIEW, "receipts-model", m); // counts again, when it is open
        if m.working.is_none() {
            self.settle();
        }
        if let Some(menu) = self.app.try_state::<TrayMenu>() {
            menu.update(m);
        }
        let Some(w) = self.app.get_webview_window(RECEIPT) else {
            return;
        };
        let open = w.is_visible().unwrap_or(false);
        if !m.visible {
            let _ = w.hide();
        } else if !open {
            show_receipt_quietly(&w);
        }
    }

    fn pointer(&self) -> Option<([f64; 4], [f64; 2])> {
        let at = self.app.cursor_position().ok()?;
        let screen = self.app.monitor_from_point(at.x, at.y).ok()??;
        let (p, size) = (screen.position(), screen.size());
        let (x, y, w, h) = (p.x as f64, p.y as f64, size.width as f64, size.height as f64);
        Some(([x, y, w, h], [(at.x - x) / w, (at.y - y) / h]))
    }

    /// The undo shortcut: the card, with the keyboard on it.
    fn receipt_asks(&self) {
        if let Some(w) = self.app.get_webview_window(RECEIPT) {
            let _ = w.show();
            let _ = w.set_focus();
        }
    }

    fn overlay_changed(&self, m: &OverlayModel) {
        self.away.asks(m.confirm.is_some());
        if let Some(app) = self.app.try_state::<Arc<App>>() {
            let mut asked = app.asked.lock().unwrap();
            match &m.confirm {
                Some(c) if asked.as_ref().is_none_or(|(id, _)| *id != c.confirm_id) => {
                    *asked = Some((c.confirm_id.clone(), std::time::Instant::now()));
                }
                Some(_) => {}
                None => *asked = None,
            }
        }
        for label in [OVERLAY, PILL, POPOVER] {
            let _ = self.app.emit_to(label, "overlay-model", m);
        }
        apply_overlay_windows(&self.app, m);
        // A finished task's overlay hides after a while unless something new came.
        if matches!(
            m.state,
            CompanionState::Done | CompanionState::Error | CompanionState::Paused
        ) {
            let (handle, rev) = (self.app.clone(), m.rev);
            std::thread::spawn(move || {
                std::thread::sleep(LINGER);
                if let Some(app) = handle.try_state::<Arc<App>>() {
                    let now = app.bridge.overlay();
                    if now.rev == rev {
                        hide(&handle, OVERLAY);
                    }
                }
            });
        }
    }
}

/// Top right, over the user's app, without taking the keyboard.
fn show_receipt_quietly(w: &tauri::WebviewWindow) {
    if let Ok(Some(mon)) = w.primary_monitor() {
        let k = mon.scale_factor();
        let (p, size) = (mon.position(), mon.size());
        let x = p.x + size.width as i32 - (RECEIPT_WIDTH * k) as i32;
        let _ = w.set_position(tauri::PhysicalPosition::new(x, p.y));
    }
    let _ = w.set_focusable(false);
    let _ = w.show();
    let _ = w.set_focusable(true);
}

fn hide(app: &AppHandle, label: &str) {
    if let Some(w) = app.get_webview_window(label) {
        let _ = w.hide();
    }
}

/// Show the overlay while there is something to show (click-through, over the
/// captured monitor) and the confirm pill while a confirmation is open.
fn apply_overlay_windows(app: &AppHandle, m: &OverlayModel) {
    if let Some(w) = app.get_webview_window(OVERLAY) {
        if m.state == CompanionState::Idle && m.drawings.is_empty() && m.question.is_none() {
            let _ = w.hide();
        } else {
            if let Some([x, y, width, height]) = m.display {
                let _ = w.set_position(tauri::PhysicalPosition::new(x as i32, y as i32));
                let _ = w.set_size(tauri::PhysicalSize::new(width as u32, height as u32));
            } else if let Ok(Some(mon)) = w.primary_monitor() {
                let _ = w.set_position(*mon.position());
                let _ = w.set_size(*mon.size());
            }
            // The overlay never takes a click or focus; it only draws.
            let _ = w.show();
            let _ = w.set_ignore_cursor_events(true);
        }
    }
    if let Some(w) = app.get_webview_window(PILL) {
        if m.confirm.is_some() && !w.is_visible().unwrap_or(false) {
            // A first logical size, bottom centre of the primary monitor.
            let _ = w.set_size(tauri::LogicalSize::new(PILL_SIZE.0, PILL_SIZE.1));
            if let Ok(Some(mon)) = w.primary_monitor() {
                let k = mon.scale_factor();
                let (pw, ph) = ((PILL_SIZE.0 * k) as i32, (PILL_SIZE.1 * k) as i32);
                let p = mon.position();
                let x = p.x + (mon.size().width as i32 - pw) / 2;
                let y = p.y + mon.size().height as i32 - ph - (60.0 * k) as i32;
                let _ = w.set_position(tauri::PhysicalPosition::new(x, y));
            }
            let _ = w.show();
            let _ = w.set_focus();
        } else if m.confirm.is_none() {
            let _ = w.hide();
        }
    }
}

#[derive(serde::Serialize)]
struct Boot {
    lang: &'static str,
    fake: bool,
    modes: Vec<&'static str>,
    /// The mode names the UI shows but cannot enable.
    gated: Vec<&'static str>,
    backend: &'static str,
    brain: BrainStatus,
}

#[tauri::command]
fn boot(handle: AppHandle, app: State<'_, Arc<App>>, locale: Option<String>) -> Boot {
    // The webview's navigator.language wins over the environment: Windows sets
    // no LANG, and the webview knows the OS display language.
    let lang = locale
        .filter(|l| !l.is_empty())
        .map(|l| Lang::from_locale(&l))
        .unwrap_or(app.lang);
    app.away.set_system_language(lang);
    let lang = app.away.language(); // the one picked in Settings comes first
    if let Some(menu) = handle.try_state::<TrayMenu>() {
        menu.speak(lang, &app.bridge.receipts());
    }
    // A start can hold the brain for up to a minute; never block the UI on it.
    let brain = match app.brain.try_lock() {
        Ok(mut b) => b.status(),
        Err(_) => BrainStatus::Checking,
    };
    Boot {
        lang: lang.code(),
        fake: app.fake,
        modes: MODES.iter().map(|m| m.as_str()).collect(),
        // Drive is listed always; it is locked until the user allows it in Settings.
        gated: if DRIVE_VERIFIED && app.settings.get().drive_consent {
            vec![]
        } else {
            vec!["drive"]
        },
        backend: if app.fake { "fake" } else { OsFactory.label() },
        brain,
    }
}

#[tauri::command]
fn ask(
    handle: AppHandle,
    app: State<'_, Arc<App>>,
    text: String,
    mode: String,
    app_name: Option<String>,
    previous: Option<u64>,
    // `previous` is a push to talk whose words the user fixed or confirmed.
    corrects: Option<bool>,
) -> Result<u64, AppError> {
    let s = app.settings.get();
    // Nothing is sent before the user read what is sent. Each company in the
    // AI list has its own yes, which the brain checks before every request.
    if !s.consent_given {
        return Err(AppError {
            code: "consent",
            detail: None,
        });
    }
    if app.ptt.recording() {
        return Err(AppError {
            code: "busy",
            detail: None,
        });
    }
    let mode = openpa_app_core::models::effective_mode(app.fake, &mode).to_string();
    app.voice.stop();
    if mode == "drive" {
        hide(&handle, POPOVER);
    }
    let result = match previous {
        Some(id) if corrects == Some(true) => app.bridge.correct_heard(&text, &mode, app_name.as_deref(), id),
        Some(id) => app.bridge.follow_up(&text, &mode, app_name.as_deref(), id),
        None => app.bridge.ask(&text, &mode, app_name.as_deref()),
    };
    if result.is_err() && mode == "drive" {
        show_popover(&handle);
    }
    result
}

/// Running apps for Private mode. Blocking OS calls: off the main thread.
#[tauri::command]
async fn list_apps(app: State<'_, Arc<App>>) -> Result<Vec<AppEntry>, AppError> {
    let bridge = app.bridge.clone();
    tauri::async_runtime::spawn_blocking(move || bridge.list_apps())
        .await
        .map_err(|_| AppError {
            code: "generic",
            detail: None,
        })?
}

/// The pill's answer. Only an open confirmation takes it.
#[tauri::command]
fn confirm_answer(app: State<'_, Arc<App>>, confirm_id: String, approved: bool, key: bool) {
    let settled = app
        .asked
        .lock()
        .unwrap()
        .as_ref()
        .is_some_and(|(id, since)| *id == confirm_id && since.elapsed() >= APPROVE_SETTLE);
    if approved && !settled {
        return; // a no always counts
    }
    let by = if key { By::Key } else { By::Click };
    app.bridge.answer_confirm(&confirm_id, approved, by);
}

#[tauri::command]
fn receipts_model(app: State<'_, Arc<App>>) -> ReceiptsModel {
    app.bridge.receipts()
}

/// The receipt window's buttons: last, all, asked (the yes to the undo
/// shortcut), interrupted, keep, again, demo, stop, close.
#[tauri::command]
fn receipt_action(window: tauri::WebviewWindow, app: State<'_, Arc<App>>, action: String) -> Result<(), AppError> {
    match action.as_str() {
        "asked" => {
            app.bridge.undo("asked")?;
            // Out and in again without the keyboard: it goes back to the user's app.
            let _ = window.hide();
            show_receipt_quietly(&window);
        }
        "stop" => app.bridge.stop_undo(),
        "close" => app.bridge.show_receipt(false),
        a => return app.bridge.undo(a),
    }
    Ok(())
}

/// The Undo button in the main window: the same as the undo shortcut. It
/// shows what the last task changed and undoes nothing.
#[tauri::command]
fn undo_show(app: State<'_, Arc<App>>) {
    app.bridge.press_undo_shortcut();
}

/// "Save as file": the shown receipt goes to the Downloads folder; its name.
/// Not Documents, which Windows may copy to OneDrive. The page can't choose
/// the text, the name or the folder.
#[tauri::command]
fn receipt_save(handle: AppHandle, app: State<'_, Arc<App>>) -> Result<String, AppError> {
    let failed = |detail: String| AppError {
        code: "not_saved",
        detail: Some(detail),
    };
    if app.fake {
        return Err(failed("a test run saves nothing".into()));
    }
    let receipt = app.bridge.receipts().receipt.ok_or(AppError {
        code: "no_receipt",
        detail: None,
    })?;
    let dir = handle.path().download_dir().map_err(|e| failed(e.to_string()))?;
    openpa_app_core::receipts::save(&receipt, &dir).map_err(failed)
}

/// What Open PA did in the last 30 days, counted by the brain on this PC.
#[tauri::command]
async fn overview(app: State<'_, Arc<App>>) -> Result<serde_json::Value, String> {
    let app = app.inner().clone();
    if app.fake {
        return Err("a test run has no history".into());
    }
    tauri::async_runtime::spawn_blocking(move || extra::cli(&app)?.overview())
        .await
        .map_err(|e| e.to_string())?
}

/// Async, so the window is not built inside the page's own call (that hangs on Windows).
#[tauri::command]
async fn overview_open(handle: AppHandle) {
    show_overview(&handle);
}

fn show_overview(handle: &AppHandle) {
    if let Some(w) = handle.get_webview_window(OVERVIEW) {
        let _ = w.unminimize();
        let _ = w.set_focus();
        return;
    }
    let app = handle.clone();
    // Its own thread: a menu click arrives on the main one, which the build waits for.
    std::thread::spawn(move || {
        let windows = &app.config().app.windows;
        let made = windows.iter().find(|w| w.label == OVERVIEW);
        let built = made.map(|c| tauri::WebviewWindowBuilder::from_config(&app, c).and_then(|b| b.build()));
        if let Some(Err(e)) = built {
            eprintln!("overview: {e}");
        }
    });
}

/// From the popover: show the receipt, or start the demo. Undoing stays with
/// the receipt's own buttons.
#[tauri::command]
fn undo_open(app: State<'_, Arc<App>>, demo: bool) -> Result<(), AppError> {
    if demo {
        return app.bridge.undo("demo");
    }
    app.bridge.show_receipt(true);
    if app.bridge.receipts().has_card() {
        Ok(())
    } else {
        Err(AppError {
            code: "no_receipt",
            detail: None,
        })
    }
}

/// The page of the pill or the receipt says how high its card is. The pill
/// grows up from its bottom edge, the receipt down from its top.
#[tauri::command]
fn fit_card(window: tauri::WebviewWindow, height: f64) {
    let (width, up) = match window.label() {
        PILL => (PILL_SIZE.0, true),
        RECEIPT => (RECEIPT_WIDTH, false),
        _ => return,
    };
    let (Ok(at), Ok(old), Ok(Some(mon))) = (window.outer_position(), window.outer_size(), window.current_monitor())
    else {
        return;
    };
    let work = mon.work_area();
    let (height, y) = card_place(
        height,
        mon.scale_factor(),
        (work.position.y, work.size.height),
        (at.y, at.y + old.height as i32),
        up,
    );
    let _ = window.set_size(tauri::PhysicalSize::new((width * mon.scale_factor()) as u32, height));
    let _ = window.set_position(tauri::PhysicalPosition::new(at.x, y));
}

/// The tray menu, with undo as in the Mac app's menu.
struct TrayMenu {
    lang: Mutex<Lang>,
    open: MenuItem<tauri::Wry>,
    seen: MenuItem<tauri::Wry>,
    quit: MenuItem<tauri::Wry>,
    last: MenuItem<tauri::Wry>,
    all: MenuItem<tauri::Wry>,
    show: MenuItem<tauri::Wry>,
    demo: MenuItem<tauri::Wry>,
}

impl TrayMenu {
    fn new(app: &AppHandle, lang: Lang) -> tauri::Result<Self> {
        let item = |id: &str, key, on| MenuItem::with_id(app, id, i18n::t(lang, key), on, None::<&str>);
        Ok(TrayMenu {
            lang: Mutex::new(lang),
            open: item("open", "tray.open", true)?,
            seen: item("overview", "over.open", true)?,
            quit: item("quit", "tray.quit", true)?,
            last: item("undo-last", "undo.last", false)?,
            all: item("undo-all", "undo.all", false)?,
            show: item("undo-show", "undo.menu.show", false)?,
            demo: item("undo-demo", "undo.menu.demo", false)?,
        })
    }

    /// The same menu in another language.
    fn speak(&self, lang: Lang, m: &ReceiptsModel) {
        if std::mem::replace(&mut *self.lang.lock().unwrap(), lang) == lang {
            return;
        }
        for (item, key) in [
            (&self.open, "tray.open"),
            (&self.seen, "over.open"),
            (&self.quit, "tray.quit"),
            (&self.all, "undo.all"),
            (&self.show, "undo.menu.show"),
            (&self.demo, "undo.menu.demo"),
        ] {
            let _ = item.set_text(i18n::t(lang, key));
        }
        self.update(m);
    }

    fn update(&self, m: &ReceiptsModel) {
        let lang = *self.lang.lock().unwrap();
        let last = i18n::t(lang, "undo.last");
        let text = match m.blocked {
            Some(Blocked::Final) => format!("{last} ({})", i18n::t(lang, "undo.blocked.final")),
            Some(Blocked::Unclear) => format!("{last} ({})", i18n::t(lang, "undo.blocked.unclear")),
            None => last.to_string(),
        };
        let _ = self.last.set_text(text);
        let _ = self.last.set_enabled(m.can_undo_last());
        let _ = self.all.set_enabled(m.can_undo());
        let _ = self.show.set_enabled(m.has_card());
        let _ = self.demo.set_enabled(m.available && m.working.is_none());
    }
}

#[tauri::command]
fn overlay_model(app: State<'_, Arc<App>>) -> OverlayModel {
    app.bridge.overlay()
}

#[tauri::command]
fn stop_task(app: State<'_, Arc<App>>, id: u64) -> bool {
    let stopped = app.bridge.stop(id);
    if stopped {
        app.voice.stop();
        app.ptt.abort_task(id);
    }
    stopped
}

/// The user's Continue for a task that waits since the screen was locked.
#[tauri::command]
fn continue_task(app: State<'_, Arc<App>>, id: u64) -> bool {
    app.bridge.go_on(id)
}

#[tauri::command]
fn list_tasks(app: State<'_, Arc<App>>) -> Vec<TaskInfo> {
    app.bridge.tasks()
}

/// `retry` starts a brain when none answers; otherwise it only looks.
#[tauri::command]
async fn brain_status(handle: AppHandle, app: State<'_, Arc<App>>, retry: bool) -> Result<BrainStatus, ()> {
    let app = app.inner().clone();
    tauri::async_runtime::spawn_blocking(move || ensure_brain(&handle, &app, retry))
        .await
        .map_err(|_| ())
}

/// The app's resource folder (where a bundle puts `brain/`), set once at startup.
static RESOURCE_DIR: std::sync::OnceLock<std::path::PathBuf> = std::sync::OnceLock::new();

pub(crate) fn resource_dir() -> Option<std::path::PathBuf> {
    RESOURCE_DIR.get().cloned()
}

pub(crate) fn ensure_brain(handle: &AppHandle, app: &Arc<App>, start: bool) -> BrainStatus {
    let mut brain = app.brain.lock().unwrap();
    let own_only = app.settings.get().auto_start_brain || app.fake;
    brain.set_own_only(own_only);
    app.bridge.set_own_only(own_only);
    if !start {
        let status = brain.status();
        app.bridge.set_owner(brain.owner());
        return status;
    }
    let exe = std::env::current_exe().unwrap_or_default();
    let python = brain::find_python(&exe, resource_dir().as_deref(), &|k| std::env::var(k).ok());
    // Where the brain comes from, for a bug report (a path, never a key).
    eprintln!(
        "brain: python {} (resource folder {})",
        python
            .as_deref()
            .map(|p| p.display().to_string())
            .unwrap_or_else(|| "none".into()),
        resource_dir()
            .map(|d| d.display().to_string())
            .unwrap_or_else(|| "unknown".into())
    );
    if brain.owner().is_none() {
        app.ai.starting(); // before the settings are read: a later change still counts
    }
    let settings = app.settings.get();
    if !settings.auto_start_brain && !app.fake {
        let status = brain.status();
        app.bridge.set_owner(brain.owner());
        app.ai.started(None);
        return status;
    }
    let extra = settings.brain_args(app.fake);
    let mut given = None;
    let env = || {
        // Only the keys of the AIs the user turned on and allowed.
        let wanted = app.ai.wanted();
        let mut env = app.keys.brain_env(&wanted)?;
        env.extend(settings.brain_env());
        given = Some(wanted.intersection(&app.keys.saved()?).copied().collect());
        if app.fake {
            // A scripted run changes nobody's AI list, journal or notes.
            let dir = std::env::temp_dir().join(format!("openpa-fake-{}", std::process::id()));
            env.push(("OPENPA_DATA_DIR".into(), Secret::new(dir.to_string_lossy())));
        }
        Ok(env)
    };
    let status = brain.ensure(python.as_deref(), env, &extra, brain::START_WAIT);
    if brain.owner().is_none() {
        app.ai.started(None);
        *app.link.lock().unwrap() = None;
    } else if given.is_some() {
        app.ai.started(given);
        ai_list::connect(handle, app, &brain);
    } else if app.link.lock().unwrap().is_none() {
        ai_list::connect(handle, app, &brain);
    }
    // Sessions present this brain's owner proof; Drive needs it.
    app.bridge.set_owner(brain.owner());
    app.bridge.set_brain_url(brain.url());
    // A brain that just started may know of a task a crash cut off.
    if matches!(status, BrainStatus::Started) && brain.owner().is_some() {
        let bridge = app.bridge.clone();
        std::thread::spawn(move || bridge.look_for_interrupted());
    }
    if let Some(note) = brain.moved_note() {
        eprintln!("brain: {note}");
    }
    status
}

fn show_popover(app: &AppHandle) {
    match app.get_webview_window(POPOVER) {
        Some(w) => {
            // Top centre of the primary monitor, like a launcher bar.
            if let Ok(Some(mon)) = w.primary_monitor() {
                let k = mon.scale_factor();
                let (p, size) = (mon.position(), mon.size());
                let x = p.x + (size.width as i32 - (BAR_WIDTH * k) as i32) / 2;
                let y = p.y + (size.height as f64 * 0.18) as i32;
                let _ = w.set_position(tauri::PhysicalPosition::new(x, y));
            }
            let shown = w.show();
            let _ = w.set_focus();
            let _ = w.emit("summon", ());
            eprintln!("popover: show -> {shown:?}, visible = {:?}", w.is_visible());
        }
        None => eprintln!(
            "popover: no window with label {POPOVER}; windows: {:?}",
            app.webview_windows().keys().collect::<Vec<_>>()
        ),
    }
}

pub(crate) fn toggle_popover(app: &AppHandle) {
    match app.get_webview_window(POPOVER) {
        Some(w) if w.is_visible().unwrap_or(false) => {
            if let Some(state) = app.try_state::<Arc<App>>() {
                state.ptt.cancel();
            }
            let _ = w.hide();
        }
        _ => {
            let just_hidden = BLUR_HIDDEN
                .lock()
                .unwrap()
                .is_some_and(|t| t.elapsed() < std::time::Duration::from_millis(400));
            if !just_hidden {
                show_popover(app);
            }
        }
    }
}

/// Stop the brain this app started. If a start is still in progress the lock is
/// busy: the process is exiting anyway, and the brain exits by itself when its
/// stdin (held by this process) closes.
fn stop_brain(app: &AppHandle) {
    if let Some(state) = app.try_state::<Arc<App>>()
        && let Ok(mut brain) = state.brain.try_lock()
    {
        brain.shutdown();
    }
}

fn quit(app: &AppHandle) {
    stop_brain(app);
    app.exit(0);
}

/// `identifier` in tauri.conf.json: the name of the app's config folder.
const BUNDLE_ID: &str = "io.github.ashokram-si.openpa.desktop";

/// The uninstaller's `--forget keys` or `--forget history`. 0: all gone.
fn forget(what: Result<forget::What, String>) -> Result<(), String> {
    match what? {
        forget::What::Keys => forget::keys(&KeyStore::os()),
        forget::What::History => {
            let data = forget::folder(&forget::data_folder().ok_or("no user folder")?);
            let app = match std::env::var_os("APPDATA").filter(|d| !d.is_empty()) {
                Some(dir) => forget::folder(&std::path::Path::new(&dir).join(BUNDLE_ID)),
                None => Ok(()),
            };
            data.and(app)
        }
    }
}

fn main() {
    if let Some(what) = forget::asked(std::env::args()) {
        std::process::exit(forget(what).is_err().into());
    }
    let fake = std::env::args().any(|a| a == "--fake");
    // One app per user session: a second start shows the first one's window.
    let running = match instance::first(fake) {
        instance::Start::First(held) => held,
        instance::Start::Second => return,
    };
    let lang = Lang::from_env(&|k| std::env::var(k).ok());

    let app = tauri::Builder::default()
        .plugin(tauri_plugin_global_shortcut::Builder::new().build())
        .invoke_handler(tauri::generate_handler![
            boot,
            ask,
            stop_task,
            continue_task,
            list_tasks,
            brain_status,
            ai_list::ai_view,
            ai_list::ai_set,
            ai_list::ai_allow,
            ai_list::ai_withdraw,
            ai_list::ai_check,
            ai_list::ai_download,
            ai_list::ai_download_cancel,
            ai_list::ai_key_save,
            ai_list::ai_key_remove,
            list_apps,
            confirm_answer,
            overlay_model,
            receipts_model,
            receipt_action,
            receipt_save,
            overview,
            overview_open,
            fit_card,
            undo_open,
            undo_show,
            extra::settings_get,
            extra::settings_set,
            extra::accept_consent,
            extra::set_context,
            extra::ptt_press,
            extra::ptt_release,
            extra::speech_status,
            extra::speech_install,
            extra::speech_cancel,
            extra::speech_remove,
            extra::history_list,
            extra::history_clear,
            extra::notes,
            extra::new_version,
            extra::permissions_check,
            extra::onboarding,
            extra::fit_popover,
            extra::hide_popover,
            extra::list_mics,
            extra::mic_level
        ])
        .setup(move |tauri_app| {
            let handle = tauri_app.handle().clone();
            let url = std::env::var("OPENPA_BRAIN_URL").unwrap_or_else(|_| DEFAULT_BRAIN_URL.to_string());
            let factory: Arc<dyn BackendFactory> = if fake {
                Arc::new(FakeFactory)
            } else {
                Arc::new(OsFactory)
            };
            // Settings and history live in the app's config folder; `--fake` keeps
            // everything in memory and touches no file and no credential store.
            if let Ok(dir) = tauri_app.path().resource_dir() {
                let _ = RESOURCE_DIR.set(dir);
            }
            let config_dir = tauri_app.path().app_config_dir().ok();
            let (settings, history, ai) = match (&config_dir, fake) {
                (Some(dir), false) => (SettingsStore::open(dir), History::open(dir), Ai::open(dir)),
                _ => (SettingsStore::memory(), History::memory(), Ai::memory()),
            };
            let (microphone, speaker): (Box<dyn mic::Microphone>, Box<dyn speech::Speaker>) = if fake {
                (
                    Box::new(mic::ToneMic::default()),
                    Box::new(speech::FakeSpeaker::default()),
                )
            } else {
                (mic::system_mic(), speech::system_speaker())
            };
            let mic_label = microphone.label();
            let voice = Arc::new(Voice::new(speaker));
            let desktop = if fake { Box::new(away::Silent) } else { away::system() };
            let away = AwayNotice::new(desktop, settings.clone(), lang);
            let bridge = Bridge::new(
                BridgeConfig {
                    brain_url: url.clone(),
                    seconds: TASK_SECONDS,
                    drive_available: DRIVE_VERIFIED,
                },
                factory,
                Arc::new(Sink {
                    app: handle.clone(),
                    settings: settings.clone(),
                    history: history.clone(),
                    voice: voice.clone(),
                    away: away.clone(),
                }),
            );
            let state = Arc::new(App {
                lang,
                fake,
                brain: Mutex::new(BrainManager::new(&url)?),
                ptt: Arc::new(Ptt::new(bridge.clone(), microphone)),
                bridge,
                keys: if fake { KeyStore::memory() } else { KeyStore::os() },
                ai,
                link: Mutex::new(None),
                link_serial: AtomicU64::new(0),
                settings,
                history,
                voice,
                away,
                mic_label,
                context: Mutex::new(("dry-run".into(), None)),
                hotkey: Mutex::new(HotkeySupport::Global),
                undo_hotkey: Mutex::new(HotkeySupport::Off),
                cancel_install: Mutex::new(None),
                flow: Mutex::new(None),
                asked: Mutex::new(None),
            });
            state.ptt.set_device(&state.settings.get().mic_device);
            tauri_app.manage(state.clone());
            // The windows are `"create": false` in tauri.conf.json and built only
            // now: a page that loads before `manage` gets "state not managed" from
            // its first command (`boot`), which WebView2 on Windows hits.
            // The overview is built when it is opened, and gone when it is closed.
            for config in tauri_app.config().app.windows.clone() {
                if config.label == OVERVIEW {
                    continue;
                }
                tauri::WebviewWindowBuilder::from_config(&handle, &config)?.build()?;
            }
            state.bridge.set_drive_consent(state.settings.get().drive_consent);

            let items = TrayMenu::new(&handle, state.away.language())?;
            let line = PredefinedMenuItem::separator(&handle)?;
            let end = PredefinedMenuItem::separator(&handle)?;
            let menu = Menu::with_items(
                &handle,
                &[
                    &items.open,
                    &items.seen,
                    &line,
                    &items.last,
                    &items.all,
                    &items.show,
                    &items.demo,
                    &end,
                    &items.quit,
                ],
            )?;
            items.update(&state.bridge.receipts());
            tauri_app.manage(items);
            extra::register_shortcuts(&handle, &state);
            let mut tray = TrayIconBuilder::new()
                .tooltip(i18n::t(lang, "tray.tooltip"))
                .menu(&menu)
                .show_menu_on_left_click(false)
                .on_menu_event(|app, event| match event.id().as_ref() {
                    "open" => show_popover(app),
                    "quit" => quit(app),
                    "overview" => show_overview(app),
                    id => {
                        let Some(state) = app.try_state::<Arc<App>>() else {
                            return;
                        };
                        match id {
                            "undo-show" => state.bridge.show_receipt(true),
                            "undo-last" | "undo-all" | "undo-demo" => {
                                if let Err(e) = state.bridge.undo(&id["undo-".len()..]) {
                                    eprintln!("undo: {}", e.code);
                                }
                            }
                            _ => {}
                        }
                    }
                })
                .on_tray_icon_event(|tray, event| {
                    if let TrayIconEvent::Click {
                        button: MouseButton::Left,
                        button_state: MouseButtonState::Up,
                        ..
                    } = event
                    {
                        toggle_popover(tray.app_handle());
                    }
                });
            if let Some(icon) = tauri_app.default_window_icon() {
                tray = tray.icon(icon.clone());
            }
            tray.build(&handle)?;
            let shown = handle.clone();
            running.on_second_start(move || {
                let app = shown.clone();
                let _ = shown.run_on_main_thread(move || show_popover(&app));
            });

            // The popover hides when it loses focus or is closed; only Quit exits.
            if let Some(w) = tauri_app.get_webview_window(POPOVER) {
                let hide = w.clone();
                let blur_handle = handle.clone();
                w.on_window_event(move |e| match e {
                    WindowEvent::Focused(false) => {
                        // The first-run guide stays open while it is being used, and the
                        // bar stays while the microphone records (its stop button is there).
                        let (onboarded, recording) = blur_handle
                            .try_state::<Arc<App>>()
                            .map(|a| (a.settings.get().onboarded, a.ptt.recording()))
                            .unwrap_or((true, false));
                        // OPENPA_KEEP_POPOVER=1 keeps it open for screenshots and tests.
                        if onboarded && !recording && std::env::var_os("OPENPA_KEEP_POPOVER").is_none() {
                            *BLUR_HIDDEN.lock().unwrap() = Some(std::time::Instant::now());
                            let _ = hide.hide();
                        }
                    }
                    WindowEvent::CloseRequested { api, .. } => {
                        api.prevent_close();
                        if let Some(state) = blur_handle.try_state::<Arc<App>>() {
                            state.ptt.cancel();
                        }
                        let _ = hide.hide();
                    }
                    _ => {}
                });
            }

            // The overlay and the pill are hidden, never closed; the overlay takes no input.
            for label in [OVERLAY, PILL, RECEIPT] {
                if let Some(w) = tauri_app.get_webview_window(label) {
                    let hide = w.clone();
                    w.on_window_event(move |e| {
                        // The user went on elsewhere: what the card asked is over.
                        if label == RECEIPT
                            && matches!(e, WindowEvent::Focused(false))
                            && let Some(app) = hide.try_state::<Arc<App>>()
                        {
                            app.bridge.receipt_left();
                        }
                        if let WindowEvent::CloseRequested { api, .. } = e {
                            api.prevent_close();
                            let _ = hide.hide();
                            if label == RECEIPT
                                && let Some(app) = hide.try_state::<Arc<App>>()
                            {
                                app.bridge.show_receipt(false);
                            }
                        }
                    });
                }
            }
            // Start the brain in the background; the UI shows "checking" until then.
            let bg = state.clone();
            let notify = handle.clone();
            std::thread::spawn(move || {
                let status = ensure_brain(&notify, &bg, true);
                let _ = notify.emit_to(POPOVER, "brain-status", status);
            });
            if cfg!(debug_assertions) || fake {
                show_popover(&handle);
            }
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building the Open PA app");

    app.run(|handle, event| {
        // No window is "the app": closing the popover keeps the tray item.
        if let RunEvent::ExitRequested { api, code, .. } = &event
            && code.is_none()
        {
            api.prevent_exit();
        }
        if let RunEvent::Exit = event {
            stop_brain(handle);
        }
    });
}
