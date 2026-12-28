//! OS side effects of a settings change: launch at login and notifications.

use std::sync::Arc;

use openpa_app_core::autostart::system_autostart;
use openpa_app_core::settings::Settings;

use crate::App;

pub fn apply(app: &Arc<App>, before: &Settings, after: &Settings) {
    if after.away_notices && !before.away_notices && !app.fake && app.away.refused() {
        // The switch must say what is true.
        let _ = app.settings.update(|s| s.away_notices = false);
    }
    if !after.away_notices {
        app.away.clear();
    }
    if before.launch_at_login == after.launch_at_login || app.fake {
        return;
    }
    let Some(auto) = system_autostart() else { return };
    let exe = std::env::current_exe().unwrap_or_default();
    let result = if after.launch_at_login {
        auto.enable(&exe)
    } else {
        auto.disable()
    };
    if let Err(e) = result {
        eprintln!("launch at login: {e}");
        // The setting must say what is true.
        let actual = auto.is_enabled();
        let _ = app.settings.update(|s| s.launch_at_login = actual);
    }
}
