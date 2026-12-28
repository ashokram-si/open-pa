//! Settings, voice and speech-model commands of the shell. Every value the
//! webview sends is validated in `openpa-app-core` before it is stored or
//! reaches the brain's command line.

use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};

use openpa_app_core::brain;
use openpa_app_core::brain_cli::{BrainCli, InstallLine, SpeechStatus};
use openpa_app_core::bridge::AppError;
use openpa_app_core::hotkey::{DEFAULT_TALK, DEFAULT_UNDO, HotkeySupport, Shortcut};
use openpa_app_core::models;
use openpa_app_core::settings::Settings;
use serde::Serialize;
use serde_json::Value;
use tauri::{AppHandle, Emitter, Manager, State};
use tauri_plugin_global_shortcut::{GlobalShortcutExt, ShortcutState};

use crate::{App, POPOVER};

#[derive(Serialize)]
pub struct SettingsView {
    settings: Settings,
    /// The list of apps never touched can't be read (`SettingsStore::open`).
    never_touch_unread: bool,
    hotkey: HotkeySupport,
    /// The accelerator as the OS names it, for display.
    talk_display: String,
    undo_hotkey: HotkeySupport,
    undo_display: String,
    default_undo: &'static str,
    /// Drive mode can be allowed in this version.
    drive_available: bool,
    default_talk: &'static str,
    voice_local: bool,
    speech_models: [&'static str; 4],
    speech_models_mb: [u32; 4],
    stt_languages: [&'static str; 13],
    mic: &'static str,
    recording: bool,
}

pub fn view(app: &App) -> SettingsView {
    let s = app.settings.get();
    let shown = |text: &str| Shortcut::parse(text).map(|x| x.accelerator()).unwrap_or_default();
    SettingsView {
        hotkey: app.hotkey.lock().unwrap().clone(),
        talk_display: shown(&s.talk_shortcut),
        undo_hotkey: app.undo_hotkey.lock().unwrap().clone(),
        undo_display: shown(&s.undo_shortcut),
        default_undo: DEFAULT_UNDO,
        drive_available: crate::DRIVE_VERIFIED,
        default_talk: DEFAULT_TALK,
        voice_local: s.voice_local(),
        speech_models: models::SPEECH_MODELS,
        speech_models_mb: models::SPEECH_MODELS_MB,
        stt_languages: models::STT_LANGUAGES,
        mic: app.mic_label,
        recording: app.ptt.recording(),
        never_touch_unread: app.settings.list_unread(),
        settings: s,
    }
}

#[tauri::command]
pub fn settings_get(app: State<'_, Arc<App>>) -> SettingsView {
    view(&app)
}

/// Apply a partial change (`Settings::patched` says what the page may write);
/// the merged result is validated as a whole.
#[tauri::command]
pub fn settings_set(handle: AppHandle, app: State<'_, Arc<App>>, patch: Value) -> Result<SettingsView, String> {
    if app.ptt.live() {
        return Err("End live voice before changing settings.".into());
    }
    if patch.get("never_touch").is_some() {
        app.settings.start_new_list()?; // only when the old one can't be read
    }
    let before = app.settings.get();
    let merged = before.patched(patch, crate::DRIVE_VERIFIED)?;
    let after = app.settings.update(|s| *s = merged)?;
    apply_change(&handle, &app, &before, &after);
    Ok(view(&app))
}

/// Side effects of a settings change.
fn apply_change(handle: &AppHandle, app: &Arc<App>, before: &Settings, after: &Settings) {
    if (&before.talk_shortcut, &before.undo_shortcut) != (&after.talk_shortcut, &after.undo_shortcut) {
        register_shortcuts(handle, app);
    }
    if before.language != after.language {
        let lang = app.away.language();
        if let Some(menu) = handle.try_state::<crate::TrayMenu>() {
            menu.speak(lang, &app.bridge.receipts());
        }
        let _ = handle.emit("language", lang.code()); // the question box, the receipt and the overview
    }
    if !after.voice_on {
        app.voice.stop();
    }
    if before.mic_device != after.mic_device {
        app.ptt.set_device(&after.mic_device);
    }
    if before.drive_consent != after.drive_consent {
        // Revoking stops a Drive task at once.
        app.bridge.set_drive_consent(after.drive_consent);
    }
    if before.brain_args(app.fake) != after.brain_args(app.fake)
        || before.stt_words != after.stt_words
        || before.auto_start_brain != after.auto_start_brain
    {
        app.bridge.set_own_only(after.auto_start_brain || app.fake);
        app.ai.needs_restart();
        // Busy: a start is going on, and its end looks at the settings again.
        let ours = app.brain.try_lock().map_or(true, |b| b.owner().is_some());
        if ours {
            crate::ai_list::settle(handle, app); // when no task runs
        } else {
            let (handle, app) = (handle.clone(), app.clone());
            std::thread::spawn(move || {
                let status = crate::ensure_brain(&handle, &app, true);
                let _ = handle.emit_to(POPOVER, "brain-status", status);
            });
        }
    }
    crate::system::apply(app, before, after);
}

/// The user read what is sent. Who gets it is asked per company, in the AI list.
#[tauri::command]
pub fn accept_consent(app: State<'_, Arc<App>>) -> Result<SettingsView, String> {
    // The same answer the client core keeps for the command-line clients
    // (~/.openpa/client-consent.json), so the run's own consent step, which
    // checks the brain's live recipients, finds it. `--fake` keeps nothing.
    if !app.fake {
        let mut gate = openpa_client_core::consent::Gate::new(
            openpa_client_core::consent::default_path(),
            true,
            Box::new(|_, _| None),
        );
        gate.check(&[], &mut |_| {}, &mut || {})?;
    }
    app.settings.update(|s| s.consent_given = true)?;
    Ok(view(&app))
}

/// The popover's current mode and app, for the talk key.
#[tauri::command]
pub fn set_context(app: State<'_, Arc<App>>, mode: String, app_name: Option<String>) {
    let mut context = app.context.lock().unwrap();
    if *context != (mode.clone(), app_name.clone()) && app.ptt.live() {
        app.ptt.cancel();
    }
    *context = (mode, app_name);
}

fn check_ready(app: &App) -> Result<(String, Option<String>), AppError> {
    let s = app.settings.get();
    if !s.consent_given {
        return Err(AppError {
            code: "consent",
            detail: None,
        });
    }
    let (mode, private) = app.context.lock().unwrap().clone();
    Ok((models::effective_mode(app.fake, &mode).to_string(), private))
}

/// Start talking (the popover's Talk button; the hotkey does the same).
#[tauri::command]
pub fn ptt_press(app: State<'_, Arc<App>>, previous: Option<u64>, live: Option<bool>) -> Result<(), AppError> {
    let (mode, private) = check_ready(&app)?;
    app.voice.stop();
    app.ptt
        .begin(&mode, private.as_deref(), previous, live.unwrap_or(false))
}

#[tauri::command]
pub fn ptt_release(handle: AppHandle, app: State<'_, Arc<App>>) {
    if app.bridge.tasks().last().is_some_and(|t| t.mode == "drive") {
        crate::hide(&handle, POPOVER);
    }
    app.ptt.release();
}

/// (Re)register the talk and the undo shortcut for this session.
pub fn register_shortcuts(handle: &AppHandle, app: &Arc<App>) {
    let _ = handle.global_shortcut().unregister_all();
    let s = app.settings.get();
    // The shortcut opens or closes the bar; there the user types, or clicks the
    // mic to talk (press and release no longer drive the microphone).
    *app.hotkey.lock().unwrap() = register(handle, &s.talk_shortcut, crate::toggle_popover);
    // Shows the last task's receipt. It never undoes by itself.
    let undo = register(handle, &s.undo_shortcut, |h| {
        if let Some(app) = h.try_state::<Arc<App>>() {
            app.bridge.press_undo_shortcut();
        }
    });
    let keys = Shortcut::parse(&s.undo_shortcut).filter(|_| undo == HotkeySupport::Global);
    app.bridge.set_undo_keys(keys.map(|k| k.accelerator()));
    *app.undo_hotkey.lock().unwrap() = undo;
}

fn register(handle: &AppHandle, text: &str, run: fn(&AppHandle)) -> HotkeySupport {
    if text.is_empty() {
        return HotkeySupport::Off;
    }
    let Some(sc) = Shortcut::parse(text) else {
        return HotkeySupport::Failed {
            detail: "unknown shortcut".into(),
        };
    };
    let result = handle
        .global_shortcut()
        .on_shortcut(sc.accelerator().as_str(), move |h, _s, event| {
            if event.state() == ShortcutState::Pressed {
                run(h);
            }
        });
    match result {
        Ok(()) => HotkeySupport::Global,
        Err(e) => HotkeySupport::Failed { detail: e.to_string() },
    }
}

pub(crate) fn cli(_app: &App) -> Result<BrainCli, String> {
    let exe = std::env::current_exe().unwrap_or_default();
    brain::find_python(&exe, crate::resource_dir().as_deref(), &|k| std::env::var(k).ok())
        .map(|p| BrainCli::new(&p))
        .ok_or_else(|| "no brain was found (set OPENPA_BRAIN_PYTHON for a development brain)".to_string())
}

#[tauri::command]
pub async fn speech_status(app: State<'_, Arc<App>>) -> Result<SpeechStatus, String> {
    let app = app.inner().clone();
    tauri::async_runtime::spawn_blocking(move || cli(&app)?.speech_status())
        .await
        .map_err(|e| e.to_string())?
}

#[derive(Serialize, Clone)]
struct SpeechProgress {
    model: String,
    #[serde(flatten)]
    line: InstallLine,
}

/// Download one model, reporting `speech-progress` events. One at a time.
#[tauri::command]
pub fn speech_install(handle: AppHandle, app: State<'_, Arc<App>>, model: String) -> Result<(), String> {
    if !models::SPEECH_MODELS.contains(&model.as_str()) {
        return Err("unknown speech model".into());
    }
    let cli = cli(&app)?;
    let cancel = Arc::new(AtomicBool::new(false));
    {
        let mut slot = app.cancel_install.lock().unwrap();
        if slot.is_some() {
            return Err("a download is already running".into());
        }
        *slot = Some(cancel.clone());
    }
    let app = app.inner().clone();
    std::thread::spawn(move || {
        let emit = |line: InstallLine| {
            let _ = handle.emit_to(
                POPOVER,
                "speech-progress",
                SpeechProgress {
                    model: model.clone(),
                    line,
                },
            );
        };
        let result = cli.speech_install(&model, &cancel, &emit);
        if let Err(detail) = result {
            emit(InstallLine::Error { detail });
        }
        *app.cancel_install.lock().unwrap() = None;
    });
    Ok(())
}

#[tauri::command]
pub fn speech_cancel(app: State<'_, Arc<App>>) {
    if let Some(flag) = app.cancel_install.lock().unwrap().as_ref() {
        flag.store(true, Ordering::SeqCst);
    }
}

#[tauri::command]
pub async fn speech_remove(app: State<'_, Arc<App>>, model: String) -> Result<(), String> {
    let app = app.inner().clone();
    tauri::async_runtime::spawn_blocking(move || cli(&app)?.speech_remove(&model))
        .await
        .map_err(|e| e.to_string())?
}

// ---- History, app notes, permissions, onboarding ----

use openpa_app_core::brain_cli::{NewVersion, NotesAction, NotesAnswer};
use openpa_app_core::history::Entry;
use openpa_app_core::onboarding::{Facts, Flow, Step};
use openpa_app_core::permissions::{self, Row};

#[tauri::command]
pub fn history_list(app: State<'_, Arc<App>>) -> Vec<Entry> {
    app.history.list()
}

#[tauri::command]
pub fn history_clear(app: State<'_, Arc<App>>) -> Result<(), String> {
    app.history.clear()
}

/// Per-app notes are stored and checked by the brain; this runs its tool.
#[tauri::command]
pub async fn notes(
    app: State<'_, Arc<App>>,
    action: String,
    app_name: Option<String>,
    note: Option<String>,
) -> Result<NotesAnswer, String> {
    let app = app.inner().clone();
    tauri::async_runtime::spawn_blocking(move || {
        let cli = cli(&app)?;
        match (action.as_str(), app_name.as_deref(), note.as_deref()) {
            ("list", _, _) => cli.notes(NotesAction::List),
            ("add", Some(a), Some(n)) => cli.notes(NotesAction::Add { app: a, note: n }),
            ("remove", Some(a), _) => cli.notes(NotesAction::Remove { app: a }),
            _ => Err("bad notes request".into()),
        }
    })
    .await
    .map_err(|e| e.to_string())?
}

/// A newer version, if the user asked to be told and did not put it away yet.
/// Off: the brain is not even started for it.
#[tauri::command]
pub async fn new_version(app: State<'_, Arc<App>>) -> Result<Option<NewVersion>, String> {
    let app = app.inner().clone();
    tauri::async_runtime::spawn_blocking(move || {
        if app.fake || !app.settings.get().tell_new_version {
            return None;
        }
        let found = cli(&app).ok()?.new_version()?;
        let s = app.settings.get();
        (s.tell_new_version && s.version_seen != found.version).then_some(found)
    })
    .await
    .map_err(|e| e.to_string())
}

#[tauri::command]
pub fn permissions_check() -> Vec<Row> {
    permissions::check_now()
}

#[derive(Serialize)]
pub struct OnboardingView {
    flow: Flow,
    can_continue: bool,
    can_back: bool,
    can_skip: bool,
    skip_target: Option<Step>,
    may_send: bool,
    can_finish: bool,
    consent_covered: bool,
    permissions_ok: bool,
}

fn facts(app: &App) -> Facts {
    Facts {
        consent_covered: app.settings.get().consent_given,
        permissions_ok: permissions::all_ok(&permissions::check_now()),
    }
}

fn onboarding_view(flow: &Flow, f: Facts) -> OnboardingView {
    OnboardingView {
        can_continue: flow.can_continue(f),
        can_back: flow.can_go_back(),
        can_skip: flow.can_skip(),
        skip_target: flow.skip_target(),
        may_send: flow.may_send(f),
        can_finish: flow.can_finish(f),
        consent_covered: f.consent_covered,
        permissions_ok: f.permissions_ok,
        flow: flow.clone(),
    }
}

/// The first-run flow. `action`: "state", "next", "back", "skip", "restart".
/// The page left on is saved, so a closed first run resumes there.
#[tauri::command]
pub fn onboarding(app: State<'_, Arc<App>>, action: String) -> Result<OnboardingView, String> {
    let f = facts(&app);
    let mut flow = app.flow.lock().unwrap();
    if flow.is_none() {
        let s = app.settings.get();
        *flow = Some(if s.onboarded {
            Flow {
                finished: true,
                ..Flow::default()
            }
        } else {
            Flow::resume(Some(&s.onboarding_step), f)
        });
    }
    let cur = flow.as_mut().expect("set above");
    match action.as_str() {
        "state" => {}
        "next" => {
            if cur.next(f) && cur.finished {
                app.settings.update(|s| s.onboarded = true)?;
            }
        }
        "back" => {
            cur.back();
        }
        "skip" => {
            cur.skip(f);
        }
        "restart" => {
            *cur = Flow::default();
            app.settings.update(|s| s.onboarded = false)?;
        }
        _ => return Err("unknown onboarding action".into()),
    }
    if !cur.finished {
        let key = cur.step.key();
        let _ = app.settings.update(|s| s.onboarding_step = key.into());
    }
    Ok(onboarding_view(cur, f))
}

/// The bar sizes its window to its content (logical pixels, clamped).
#[tauri::command]
pub fn fit_popover(handle: AppHandle, height: f64) {
    if let Some(w) = handle.get_webview_window(POPOVER) {
        let _ = w.set_size(tauri::LogicalSize::new(crate::BAR_WIDTH, height.clamp(64.0, 760.0)));
    }
}

/// The microphones the user can choose from (Windows; empty elsewhere).
#[tauri::command]
pub async fn list_mics() -> Result<Vec<String>, String> {
    tauri::async_runtime::spawn_blocking(openpa_app_core::mic::input_devices)
        .await
        .map_err(|e| e.to_string())
}

/// How loud the open microphone is (0..1), for the bar's waveform.
#[tauri::command]
pub fn mic_level(app: State<'_, Arc<App>>) -> Option<f32> {
    app.ptt.recording().then(|| app.ptt.level())
}

/// Esc in the bar.
#[tauri::command]
pub fn hide_popover(handle: AppHandle, app: State<'_, Arc<App>>) {
    app.ptt.cancel();
    if let Some(w) = handle.get_webview_window(POPOVER) {
        let _ = w.hide();
    }
}
