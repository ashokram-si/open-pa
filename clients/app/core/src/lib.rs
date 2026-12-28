//! The OS-neutral part of the Open PA desktop app (Tauri shell in `../shell`).
//!
//! - [`brain`]: starts the bundled or venv brain on loopback when nothing
//!   answers, stops it on quit.
//! - [`bridge`]: runs the existing `openpa-client-core` session against the
//!   brain with the OS backend for this platform (or the fakes).
//! - [`keys`]: provider keys in the OS credential store, handed to the brain
//!   only as environment.
//! - [`overlay`]: the companion overlay and confirm pill model.
//! - [`i18n`]: Dutch and English strings.

pub mod ai;
pub mod audio;
pub mod autostart;
pub mod away;
pub mod brain;
pub mod brain_cli;
pub mod bridge;
pub mod forget;
pub mod history;
pub mod hotkey;
pub mod i18n;
pub mod instance;
pub mod keys;
pub mod mic;
pub mod models;
pub mod onboarding;
pub mod os;
pub mod overlay;
pub mod owner;
pub mod permissions;
pub mod receipts;
pub mod settings;
pub mod speech;
pub mod voice;

pub use openpa_client_core as client_core;

/// Run `cmd` without a console window of its own: the release app has no
/// console on Windows, so every console child (Python, reg.exe) would open one.
pub(crate) fn quiet(cmd: &mut std::process::Command) {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    #[cfg(not(windows))]
    let _ = cmd;
}
