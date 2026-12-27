//! The OS backend for the current platform, behind one factory so the bridge
//! and its tests never name an OS. Real backends are cfg-gated: Windows
//! only. `--fake` (or a test) uses the core's fakes, which never touch
//! the real screen, pointer or keyboard.
//!
//! The real backends are built on the thread that runs the session: they are
//! not `Send`.

use openpa_client_core::backend::Backends;
use openpa_client_core::fakes;
use openpa_client_core::protocol::Mode;
use openpa_client_core::runner::{FAKE_TARGET, RunHooks};
use openpa_client_core::transport::Sockets;

pub struct Prepared {
    pub backends: Backends,
    pub hooks: RunHooks,
}

/// One running app the user can pick for Private mode.
#[derive(Debug, Clone, PartialEq, serde::Serialize)]
pub struct AppEntry {
    pub name: String,
    pub pid: u32,
}

pub trait BackendFactory: Send + Sync {
    /// `client` in session.create. Its prefix tells the brain the platform.
    fn client_name(&self) -> String;
    /// A short label for the UI and tests: "fake", "windows".
    fn label(&self) -> &'static str;
    /// Build the backends for one task: full screen, or Private mode bound to
    /// the app `private` names (fails closed when it cannot be resolved).
    fn build(&self, mode: Mode, private: Option<&str>) -> Result<Prepared, String>;
    /// Running apps with a window, for the Private mode picker.
    fn list_apps(&self) -> Result<Vec<AppEntry>, String>;
    /// Which program holds the brain's end of a connection, as the system
    /// says. None: not known, so the user is asked about it again.
    fn which_program(&self, _sockets: Sockets) -> Option<String> {
        None
    }
}

/// The fake backends: a fixture frame, a scripted tree, an input recorder.
pub struct FakeFactory;

impl BackendFactory for FakeFactory {
    fn client_name(&self) -> String {
        #[cfg(windows)]
        return openpa_windows::CLIENT_NAME.to_string();
        #[cfg(not(windows))]
        return "openpa-fake/0.2".to_string();
    }
    fn label(&self) -> &'static str {
        "fake"
    }
    fn build(&self, _mode: Mode, private: Option<&str>) -> Result<Prepared, String> {
        Ok(Prepared {
            backends: fakes::backends(private.map(|_| FAKE_TARGET)).0,
            hooks: RunHooks::fake(),
        })
    }
    fn list_apps(&self) -> Result<Vec<AppEntry>, String> {
        Ok(vec![AppEntry {
            name: "FixtureApp".into(),
            pid: FAKE_TARGET.pid,
        }])
    }
}

/// The real backends of this OS.
pub struct OsFactory;

impl BackendFactory for OsFactory {
    fn client_name(&self) -> String {
        FakeFactory.client_name()
    }

    fn label(&self) -> &'static str {
        if cfg!(windows) { "windows" } else { "unsupported" }
    }

    #[cfg(windows)]
    fn which_program(&self, sockets: Sockets) -> Option<String> {
        openpa_windows::win::probe::far_end(sockets)
    }

    // Unverified: written against clients/windows/src/lib.rs `real`, type-checked
    // only (never run on Windows).
    #[cfg(windows)]
    fn build(&self, mode: Mode, private: Option<&str>) -> Result<Prepared, String> {
        openpa_windows::win::init()?;
        let target = private.map(openpa_windows::win::find_target).transpose()?;
        let backends = openpa_windows::win::backends(target, mode == Mode::Background)?;
        let monitor = openpa_windows::win::monitor::Monitor::start()?;
        Ok(Prepared {
            backends,
            hooks: RunHooks {
                target: target.unwrap_or(FAKE_TARGET),
                user_events: Box::new(move || monitor.drain()),
                away: Some(openpa_windows::win::lock::watch()),
                consent: None,
                owner_token: None,
            },
        })
    }

    #[cfg(windows)]
    fn list_apps(&self) -> Result<Vec<AppEntry>, String> {
        use openpa_windows::win::probe;
        let mut out: Vec<AppEntry> = Vec::new();
        for (_, w) in probe::windows() {
            let pid = w.owner.pid;
            if pid == std::process::id() {
                continue; // never our own windows (winlist::not_ours)
            }
            let name = probe::image_path(pid).and_then(|p| {
                std::path::Path::new(&p)
                    .file_stem()
                    .map(|s| s.to_string_lossy().into_owned())
            });
            if let Some(name) = name
                && !openpa_client_core::privacy::is_never_touch(&name, "")
                && !out.iter().any(|a| a.pid == pid)
            {
                out.push(AppEntry { name, pid });
            }
        }
        out.sort_by_key(|a| a.name.to_lowercase());
        Ok(out)
    }

    #[cfg(not(windows))]
    fn list_apps(&self) -> Result<Vec<AppEntry>, String> {
        Err("the app list runs on Windows only".into())
    }

    #[cfg(not(windows))]
    fn build(&self, _mode: Mode, _private: Option<&str>) -> Result<Prepared, String> {
        Err("the real backends of this app run on Windows only; the macOS app is the Swift one (use --fake to try the shell)".into())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_fake_factory_builds_without_touching_the_machine() {
        let p = FakeFactory.build(Mode::DryRun, None).unwrap();
        assert_eq!(p.backends.capture.displays().len(), 1);
        assert_eq!(FakeFactory.label(), "fake");
        assert!(FakeFactory.client_name().starts_with("openpa-"));
    }
}
