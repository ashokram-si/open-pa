//! The user's AI list in the shell: its settings connection, its commands and
//! the one place that starts the brain again. The rules are in
//! `openpa_app_core::ai`; the list, the consent and the limits are the brain's.

use std::sync::Arc;
use std::sync::atomic::Ordering;

use openpa_app_core::ai::{self, After, AiView, Message};
use openpa_app_core::brain::BrainManager;
use openpa_app_core::keys::Secret;
use openpa_client_core::protocol::ev;
use openpa_client_core::settings_link::{LinkEvent, SettingsLink};
use serde_json::{Value, json};
use tauri::{AppHandle, Emitter, State};

use crate::{App, POPOVER};

fn view(app: &App) -> AiView {
    app.ai.view(&app.keys.saved().unwrap_or_default())
}

pub fn show(handle: &AppHandle, app: &App) {
    let _ = handle.emit_to(POPOVER, "ai-changed", view(app));
}

/// Connect to the brain this app started. Another brain's list is not ours.
pub fn connect(handle: &AppHandle, app: &Arc<App>, brain: &BrainManager) {
    // Held until the connection is in place: its first answer may need it.
    let mut link = app.link.lock().unwrap();
    *link = brain.owner().map(|token| {
        let (handle, app) = (handle.clone(), app.clone());
        let serial = app.link_serial.fetch_add(1, Ordering::SeqCst) + 1;
        SettingsLink::open("openpa-app", brain.url(), token.expose(), move |e| {
            // An event of a connection that was replaced says nothing any more.
            if app.link_serial.load(Ordering::SeqCst) == serial {
                heard(&handle, &app, e);
            }
        })
    });
}

fn heard(handle: &AppHandle, app: &Arc<App>, e: LinkEvent) {
    if let LinkEvent::Closed(why) = &e {
        eprintln!("ai list: {why}");
        *app.link.lock().unwrap() = None;
    }
    let s = app.settings.get();
    let After { send, moved, other_ai } = app.ai.apply(e, (&s.provider, &s.model));
    if moved {
        let _ = app.settings.update(|s| (s.provider, s.model) = Default::default());
    }
    if other_ai {
        app.bridge.forget_context();
    }
    for m in send {
        post(app, m);
    }
    show(handle, app);
    settle(handle, app);
}

/// False: there is no connection to the brain.
fn post(app: &App, (kind, data): Message) -> bool {
    app.link.lock().unwrap().as_ref().is_some_and(|l| l.send(kind, data))
}

/// The user changed something. Without a connection the brain is looked for
/// first: it may have stopped, or never started.
fn change(handle: &AppHandle, app: &Arc<App>, m: Message) {
    if !post(app, m.clone()) {
        let (handle, app) = (handle.clone(), app.clone());
        std::thread::spawn(move || {
            let status = crate::ensure_brain(&handle, &app, true);
            let _ = handle.emit_to(POPOVER, "brain-status", status);
            if !post(&app, m) {
                app.ai
                    .problem("Open PA's brain is not running, so nothing was changed. Try again.");
            }
            show(&handle, &app);
        });
    }
    show(handle, app);
}

/// Start our brain again when it should have other keys or settings, never
/// while a task, an undo or a download runs: this is asked again when those end.
pub fn settle(handle: &AppHandle, app: &Arc<App>) {
    let Ok(saved) = app.keys.saved() else { return };
    if !app.ai.restart_due(&saved) || app.ai.downloading() || app.ptt.live() || !app.bridge.hold() {
        return;
    }
    let (handle, app) = (handle.clone(), app.clone());
    std::thread::spawn(move || {
        *app.link.lock().unwrap() = None;
        app.brain.lock().unwrap().shutdown();
        let status = crate::ensure_brain(&handle, &app, true);
        app.bridge.release();
        let _ = handle.emit_to(POPOVER, "brain-status", status);
        show(&handle, &app);
        settle(&handle, &app); // something may have changed meanwhile
    });
}

#[tauri::command]
pub fn ai_view(handle: AppHandle, app: State<'_, Arc<App>>) -> AiView {
    // The newest counts come with the next `ai-changed`.
    post(&app, (ev::PROVIDERS_LIST, json!({})));
    settle(&handle, &app);
    view(&app)
}

/// Settings of one AI, or the order. The brain checks every value.
#[tauri::command]
pub fn ai_set(handle: AppHandle, app: State<'_, Arc<App>>, settings: Value) -> Result<(), String> {
    let m = app.ai.change(settings)?;
    change(&handle, &app, m);
    Ok(())
}

/// The user's yes for `receiver`, exactly as it was shown.
#[tauri::command]
pub fn ai_allow(handle: AppHandle, app: State<'_, Arc<App>>, id: String, receiver: String) {
    change(&handle, &app, app.ai.allow(&id, &receiver));
}

#[tauri::command]
pub fn ai_withdraw(handle: AppHandle, app: State<'_, Arc<App>>, id: String) {
    change(&handle, &app, app.ai.withdraw(&id));
}

#[tauri::command]
pub fn ai_check(handle: AppHandle, app: State<'_, Arc<App>>, id: String, ask: Option<bool>) {
    if let Some(m) = app.ai.check(&id, ask.unwrap_or(false)) {
        change(&handle, &app, m);
    }
}

/// Only after the user saw the size and pressed Download.
#[tauri::command]
pub fn ai_download(handle: AppHandle, app: State<'_, Arc<App>>, model: String, gb: f64) {
    if !app.ai.downloading() {
        change(&handle, &app, app.ai.download(&model, gb));
    }
}

#[tauri::command]
pub fn ai_download_cancel(app: State<'_, Arc<App>>) {
    post(&app, (ev::OLLAMA_CANCEL, json!({})));
}

#[derive(serde::Serialize)]
pub struct KeyAnswer {
    saved: bool,
    status: String,
    message: String,
}

/// Check a pasted key with its own service, then save it. A refused key is not
/// saved unless the user asks for that (`unchecked`).
#[tauri::command]
pub async fn ai_key_save(
    handle: AppHandle,
    app: State<'_, Arc<App>>,
    id: String,
    value: String,
    unchecked: bool,
) -> Result<KeyAnswer, String> {
    let app = app.inner().clone();
    tauri::async_runtime::spawn_blocking(move || {
        let name = ai::info(&id).and_then(|i| i.key).ok_or("this AI takes no key")?;
        let key = Secret::new(value.trim());
        let mut answer = KeyAnswer {
            saved: true,
            status: "unchecked".into(),
            message: String::new(),
        };
        if !unchecked {
            let said = crate::extra::cli(&app)?.key_check(&id, name, &key, app.ai.address(&id).as_deref())?;
            answer = KeyAnswer {
                saved: said.saves(&id),
                status: said.status,
                message: said.message,
            };
        }
        if answer.saved {
            app.keys.set(name, key.expose())?;
            key_changed(&handle, &app, name);
        }
        Ok(answer)
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
pub fn ai_key_remove(handle: AppHandle, app: State<'_, Arc<App>>, id: String) -> Result<(), String> {
    let name = ai::info(&id).and_then(|i| i.key).ok_or("this AI takes no key")?;
    app.keys.remove(name)?;
    key_changed(&handle, &app, name);
    Ok(())
}

fn key_changed(handle: &AppHandle, app: &Arc<App>, name: &'static str) {
    if app.ai.wanted().contains(name) {
        app.ai.needs_restart(); // the brain has the old one
    }
    show(handle, app);
    settle(handle, app);
}
