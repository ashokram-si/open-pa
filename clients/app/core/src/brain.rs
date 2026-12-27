//! The brain launcher. Mirrors `clients/windows/src/brain.rs`: when nothing
//! listens on the brain's loopback address and a brain Python is found, start
//! it, wait until it listens, and stop it when this app quits (the brain also
//! exits when its stdin closes, so it never outlives a crashed app).
//!
//! The brain only ever listens on 127.0.0.1. Provider keys reach it only as
//! its environment ([`crate::keys::KeyStore::brain_env`]); they are never
//! written to its arguments, to a file or to a log, and the brain's own output
//! kept for error messages is not the environment.

use std::io::{BufRead, BufReader, Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, ExitStatus, Stdio};
use std::sync::{Arc, Mutex};
use std::thread::JoinHandle;
use std::time::{Duration, Instant};

use crate::keys::Secret;
use crate::owner::{OwnerToken, TOKEN_ENV};
use openpa_client_core::owner;

pub const START_WAIT: Duration = Duration::from_secs(60);
/// How long the probe of an address waits (connect, then the handshake and close).
const PROBE_WAIT: Duration = Duration::from_millis(500);
const KEEP_LINES: usize = 200;
/// How long stopping the brain may take (the kill, its exit, its output closing).
const STOP_WAIT: Duration = Duration::from_secs(5);

/// Dev override: a Python that has the brain installed (a venv).
pub const PYTHON_ENV: &str = "OPENPA_BRAIN_PYTHON";

/// The brain's Python for the app at `exe`, by install layout:
/// Windows MSI: `<root>\bin\app.exe` -> `<root>\brain\python\python.exe`.
/// None outside an install (a cargo build, a copied binary).
pub fn bundled_python(exe: &Path) -> Option<PathBuf> {
    let bin = exe.parent()?;
    let python = bin.parent()?.join("brain").join("python").join("python.exe");
    python.is_file().then_some(python)
}

/// The brain's Python in the app's resource folder (Tauri bundles: MSI and
/// NSIS put it next to the program): `brain/python`.
pub fn resource_python(resource_dir: &Path) -> Option<PathBuf> {
    let base = resource_dir.join("brain").join("python");
    [base.join("python.exe"), base.join("bin").join("python3")]
        .into_iter()
        .find(|p| p.is_file())
}

/// The Python to use: the dev override, else the one in the app's resource
/// folder, else one in the older install layouts.
pub fn find_python(exe: &Path, resource_dir: Option<&Path>, get: &dyn Fn(&str) -> Option<String>) -> Option<PathBuf> {
    get(PYTHON_ENV)
        .filter(|p| !p.is_empty())
        .map(PathBuf::from)
        .filter(|p| p.is_file())
        .or_else(|| resource_dir.and_then(resource_python))
        .or_else(|| bundled_python(exe))
}

/// The brain command on `addr`, with `env` as its provider keys and `extra`
/// validated arguments (provider, speech model; see `Settings::brain_args`).
pub fn command(python: &Path, addr: SocketAddr, env: &[(String, Secret)], extra: &[String]) -> Command {
    let mut cmd = Command::new(python);
    // -I: isolated, so user site-packages and PYTHONPATH cannot load code into the brain.
    cmd.args(["-I", "-B", "-m", "openpa.cli", "serve", "--host"])
        .arg(addr.ip().to_string())
        .arg("--port")
        .arg(addr.port().to_string())
        .args(extra)
        // A stored key alone never sends anything to its company: a hosted
        // safety checker or speech service is used only when the user named
        // one, as in clients/windows/src/brain.rs.
        .arg("--only-named-hosted")
        // Turns, seconds and tokens stay at the brain's own limits: the app
        // sets none of them.
        .env("OPENPA_EXIT_WITH_APP", "1");
    crate::quiet(&mut cmd);
    // The brain this app starts serves this app only, and the proof of its
    // token is what lets it honour the user's Drive consent. `start` writes it
    // to stdin: other programs of this user can read a process's environment
    // (freefall 2275).
    cmd.arg("--owner-token-stdin").env_remove(TOKEN_ENV);
    for k in crate::keys::inherited() {
        cmd.env_remove(k);
    }
    for (k, v) in env {
        cmd.env(k, v.expose());
    }
    cmd
}

/// How the brain ends when Windows refuses to load one of its files
/// (`BLOCKED_EXIT` in src/openpa/cli.py). Its error line is the whole reason.
const BLOCKED_EXIT: i32 = 5;
/// Windows refused a program or file: ERROR_VIRUS_INFECTED,
/// ERROR_INVALID_IMAGE_HASH, ERROR_ACCESS_DISABLED_BY_POLICY and
/// ERROR_SYSTEM_INTEGRITY_POLICY_VIOLATION (`BLOCKED_CODES` in
/// src/openpa/audio/local_speech.py).
const BLOCKED_CODES: [i32; 4] = [225, 577, 1260, 4551];

fn cannot_start(program: &std::ffi::OsStr, e: &std::io::Error) -> String {
    if e.raw_os_error()
        .is_some_and(|c| cfg!(windows) && BLOCKED_CODES.contains(&c))
    {
        return blocked_program();
    }
    // The program path only: never the environment.
    format!("cannot start the brain ({}): {e}", program.to_string_lossy())
}

fn blocked_program() -> String {
    "Windows blocked a part of Open PA (python.exe): Smart App Control, or a rule of your organisation. \
     Open PA can't start without it and does not get around that. Nothing was sent."
        .into()
}

pub fn listening(addr: SocketAddr) -> bool {
    TcpStream::connect_timeout(&addr, Duration::from_millis(300)).is_ok()
}

/// A brain this app started. Dropping it stops the brain.
pub struct StartedBrain {
    child: Child,
    output: Arc<Mutex<Vec<String>>>,
    readers: Vec<JoinHandle<()>>,
    /// Ends what the brain started as well, also when this program crashes.
    #[cfg(windows)]
    _job: Option<openpa_windows::win::job::Job>,
}

impl StartedBrain {
    /// `token` is the owner token of this brain; its stdin stays open.
    pub fn start(
        mut cmd: Command,
        addr: SocketAddr,
        wait: Duration,
        token: Option<&OwnerToken>,
    ) -> Result<Self, String> {
        let mut child = cmd
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .map_err(|e| cannot_start(cmd.get_program(), &e))?;
        if let (Some(t), Some(stdin)) = (token, child.stdin.as_mut()) {
            // A brain that is gone already is reported below, with its reason.
            let _ = stdin.write_all(format!("{}\n", t.expose()).as_bytes());
        }
        let output = Arc::new(Mutex::new(Vec::new()));
        let mut readers = Vec::new();
        if let Some(out) = child.stdout.take() {
            readers.push(read_lines(out, output.clone()));
        }
        if let Some(err) = child.stderr.take() {
            readers.push(read_lines(err, output.clone()));
        }
        // Without the job the brain still ends when its stdin closes; only
        // what it started could stay.
        #[cfg(windows)]
        let job = openpa_windows::win::job::Job::around(&child)
            .map_err(|e| eprintln!("brain: {e}"))
            .ok();
        let mut brain = StartedBrain {
            child,
            output,
            readers,
            #[cfg(windows)]
            _job: job,
        };
        let start = Instant::now();
        loop {
            if let Ok(Some(status)) = brain.child.try_wait() {
                brain.stop();
                if let (Some(BLOCKED_EXIT), Some(why)) = (status.code(), brain.error_line()) {
                    return Err(why);
                }
                return Err(format!(
                    "the brain exited ({}) before it listened on {addr}.{}",
                    describe(status),
                    brain.printed()
                ));
            }
            // On Windows the TCP listener exists before the brain has finished
            // opening its control endpoint. Wait for the sessionless handshake.
            let ready = if cfg!(windows) {
                owner::listener(addr, PROBE_WAIT) == owner::Listener::OpenPA
            } else {
                listening(addr)
            };
            if ready {
                return Ok(brain);
            }
            if start.elapsed() >= wait {
                brain.stop();
                return Err(format!(
                    "the brain did not listen on {addr} within {} s, so it was stopped.{}",
                    wait.as_secs(),
                    brain.printed()
                ));
            }
            std::thread::sleep(Duration::from_millis(100));
        }
    }

    /// When the brain has exited since it started: why, with its output.
    pub fn exited(&mut self) -> Option<String> {
        let status = self.child.try_wait().ok().flatten()?;
        self.stop();
        Some(format!(
            "the brain exited ({}) while the app ran.{}",
            describe(status),
            self.printed()
        ))
    }

    fn stop(&mut self) {
        if let Some(why) = self.stop_within(STOP_WAIT) {
            eprintln!("brain: {why}");
        }
    }

    /// Stop the brain, waiting at most `wait` in all, as clients/windows does:
    /// a process the brain started can hold its output open after it is gone,
    /// and Quit must not hang on that.
    fn stop_within(&mut self, wait: Duration) -> Option<String> {
        drop(self.child.stdin.take());
        let _ = self.child.kill();
        #[cfg(windows)]
        drop(self._job.take()); // ends the rest, which could hold the output open
        let deadline = Instant::now() + wait;
        while let Ok(None) = self.child.try_wait() {
            if Instant::now() >= deadline {
                return Some(format!("it did not stop within {} s", wait.as_secs()));
            }
            std::thread::sleep(Duration::from_millis(20));
        }
        let readers = std::mem::take(&mut self.readers);
        let (tx, rx) = std::sync::mpsc::channel();
        std::thread::spawn(move || {
            for reader in readers {
                let _ = reader.join();
            }
            let _ = tx.send(());
        });
        rx.recv_timeout(deadline.saturating_duration_since(Instant::now()))
            .err()
            .map(|_| "its output stayed open after it stopped".into())
    }

    /// The brain's own last `error: ` line.
    fn error_line(&self) -> Option<String> {
        let lines = self.output.lock().unwrap_or_else(|e| e.into_inner());
        lines
            .iter()
            .rev()
            .find_map(|l| l.strip_prefix("error: ").map(str::to_string))
    }

    fn printed(&self) -> String {
        let lines = self.output.lock().unwrap_or_else(|e| e.into_inner());
        if lines.is_empty() {
            return " It printed nothing.".into();
        }
        let mut text = String::from(" Its output:");
        for line in lines.iter() {
            text.push_str("\nbrain: ");
            text.push_str(line);
        }
        text
    }
}

impl Drop for StartedBrain {
    fn drop(&mut self) {
        self.stop();
    }
}

fn read_lines(stream: impl Read + Send + 'static, output: Arc<Mutex<Vec<String>>>) -> JoinHandle<()> {
    std::thread::spawn(move || {
        let mut reader = BufReader::new(stream);
        let mut buf = Vec::new();
        while matches!(reader.read_until(b'\n', &mut buf), Ok(n) if n > 0) {
            let line = String::from_utf8_lossy(&buf).trim_end().to_string();
            buf.clear();
            let mut lines = output.lock().unwrap_or_else(|e| e.into_inner());
            lines.push(line);
            if lines.len() > KEEP_LINES {
                lines.remove(0);
            }
        }
    })
}

fn describe(status: ExitStatus) -> String {
    match status.code() {
        Some(code) => format!("exit code {code}"),
        None => "stopped by a signal".into(),
    }
}

/// What the UI shows for the brain connection.
#[derive(Debug, Clone, PartialEq, serde::Serialize)]
#[serde(tag = "state", rename_all = "kebab-case")]
pub enum BrainStatus {
    /// A start is in progress (the launcher holds the brain while it waits).
    Checking,
    /// Something answers at the address (a brain the user started).
    Connected,
    /// This app started the brain and it answers.
    Started,
    /// Nothing answers; `detail` says why (English, from the launcher).
    Disconnected { detail: String },
}

/// Owns the brain this app started, if any. Quit calls [`BrainManager::shutdown`].
pub struct BrainManager {
    url: String,
    addr: SocketAddr,
    started: Option<StartedBrain>,
    last_error: Option<String>,
    /// The token of the brain this app started, None for a brain someone else runs.
    owner: Option<OwnerToken>,
    /// Said when the asked port was held by another program and the brain moved.
    moved: Option<String>,
    /// The app starts its own brain, so one it did not start is not used. Off
    /// only when the user turned "Start the brain automatically" off.
    own_only: bool,
}

impl BrainManager {
    pub fn new(url: &str) -> Result<Self, String> {
        let addr = openpa_client_core::transport::loopback_addr(url)?;
        Ok(BrainManager {
            url: url.to_string(),
            addr,
            started: None,
            last_error: None,
            owner: None,
            moved: None,
            own_only: true,
        })
    }

    pub fn set_own_only(&mut self, on: bool) {
        self.own_only = on;
    }

    /// An Open PA brain answers at our address: is it one to talk to? One this
    /// app did not start could be another user's process, and gets nothing.
    fn answering(&self) -> BrainStatus {
        if self.started.is_some() {
            BrainStatus::Started
        } else if self.own_only {
            BrainStatus::Disconnected {
                detail: format!(
                    "An Open PA brain this app did not start is using port {}, so Open PA did not connect to it. \
                     Quit that brain, or to use a brain you started yourself, turn off \"Start the brain \
                     automatically\" in Settings.",
                    self.addr.port()
                ),
            }
        } else {
            BrainStatus::Connected
        }
    }

    /// The owner token, while the brain this app started is the one answering.
    pub fn owner(&self) -> Option<OwnerToken> {
        self.started.as_ref().and(self.owner.clone())
    }

    pub fn url(&self) -> &str {
        &self.url
    }

    /// Start a brain when nothing answers and `python` is known. `env` is read
    /// only when a brain is actually started.
    pub fn ensure(
        &mut self,
        python: Option<&Path>,
        env: impl FnOnce() -> Result<Vec<(String, Secret)>, String>,
        extra: &[String],
        wait: Duration,
    ) -> BrainStatus {
        if let Some(b) = self.started.as_mut() {
            if let Some(why) = b.exited() {
                self.started = None;
                self.last_error = Some(why);
            }
        }
        // What holds the address (the client core's probe, as the command-line
        // clients): an Open PA brain is used; another program is not talked to,
        // and our brain starts on the next free port instead.
        let place = match owner::place(self.addr, &|a| owner::listener(a, PROBE_WAIT)) {
            Ok(p) => p,
            Err(e) => return self.down(&e),
        };
        match place {
            owner::Place::Use(_) => return self.answering(),
            owner::Place::Start { addr, moved } => {
                if addr != self.addr {
                    self.addr = addr;
                    self.url = owner::url(addr);
                }
                self.moved = moved;
            }
        }
        let Some(python) = python else {
            return self.down(
                "no brain answers and no bundled brain was found (set OPENPA_BRAIN_PYTHON for a development brain)",
            );
        };
        let env = match env() {
            Ok(e) => e,
            Err(e) => return self.down(&format!("cannot read the stored keys: {e}")),
        };
        let token = match OwnerToken::new() {
            Ok(t) => t,
            Err(e) => return self.down(&e),
        };
        match StartedBrain::start(command(python, self.addr, &env, extra), self.addr, wait, Some(&token)) {
            Ok(b) => {
                self.started = Some(b);
                self.owner = Some(token);
                self.last_error = None;
                BrainStatus::Started
            }
            Err(e) => self.down(&e),
        }
    }

    /// A passive check (no start): is something answering now?
    pub fn status(&mut self) -> BrainStatus {
        if let Some(b) = self.started.as_mut() {
            if let Some(why) = b.exited() {
                self.started = None;
                self.last_error = Some(why);
            }
        }
        match owner::listener(self.addr, PROBE_WAIT) {
            owner::Listener::OpenPA => self.answering(),
            owner::Listener::Other => BrainStatus::Disconnected {
                detail: format!(
                    "another program (not an Open PA brain) answers on {}; Open PA does not talk to it",
                    self.addr
                ),
            },
            owner::Listener::Nothing => BrainStatus::Disconnected {
                detail: self.last_error.clone().unwrap_or_else(|| "nothing answers".into()),
            },
        }
    }

    /// The note to show when the brain moved to another port.
    pub fn moved_note(&self) -> Option<&str> {
        self.moved.as_deref()
    }

    fn down(&mut self, detail: &str) -> BrainStatus {
        self.last_error = Some(detail.to_string());
        BrainStatus::Disconnected {
            detail: detail.to_string(),
        }
    }

    /// Stop the brain this app started. A brain the user started is left alone.
    pub fn shutdown(&mut self) {
        self.started = None; // Drop stops it
        self.owner = None;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::net::TcpListener;

    fn free_addr() -> SocketAddr {
        TcpListener::bind("127.0.0.1:0").unwrap().local_addr().unwrap()
    }

    /// Nothing listens here. A port from `free_addr` can be another test's a
    /// moment later, and then it looks as if the brain had started.
    fn silent_addr() -> SocketAddr {
        "127.0.0.1:1".parse().unwrap()
    }

    #[test]
    fn python_is_found_by_install_layout_or_override() {
        let root = std::env::temp_dir().join(format!("ff-app-layout-{}", std::process::id()));
        let win = root.join("brain/python");
        let dev = root.join("venv/bin");
        std::fs::create_dir_all(&win).unwrap();
        std::fs::create_dir_all(&dev).unwrap();
        std::fs::create_dir_all(root.join("bin")).unwrap();
        let none = |_: &str| None;
        let msi = root.join("bin/openpa-app.exe");
        assert_eq!(find_python(&msi, None, &none), None);
        std::fs::write(win.join("python.exe"), b"").unwrap();
        std::fs::write(dev.join("python3"), b"").unwrap();
        assert_eq!(find_python(&msi, None, &none), Some(win.join("python.exe")));
        // A Tauri bundle: the resource folder holds brain/python.
        assert_eq!(resource_python(&root), Some(win.join("python.exe")));
        assert_eq!(
            find_python(Path::new("x"), Some(&root), &none),
            Some(win.join("python.exe"))
        );
        let over = |k: &str| (k == PYTHON_ENV).then(|| dev.join("python3").to_string_lossy().into_owned());
        assert_eq!(find_python(Path::new("x"), None, &over), Some(dev.join("python3")));
        let missing = |k: &str| (k == PYTHON_ENV).then(|| "/no/such/python".to_string());
        assert_eq!(find_python(Path::new("x"), None, &missing), None);
        std::fs::remove_dir_all(&root).unwrap();
    }

    #[test]
    fn the_command_is_loopback_isolated_and_carries_keys_only_as_env() {
        let addr: SocketAddr = "127.0.0.1:8799".parse().unwrap();
        let env = vec![("OPENAI_API_KEY".to_string(), Secret::new("<KEY>"))];
        let cmd = command(Path::new("python"), addr, &env, &[]);
        let args: Vec<_> = cmd.get_args().map(|a| a.to_string_lossy().into_owned()).collect();
        assert_eq!(
            args,
            [
                "-I",
                "-B",
                "-m",
                "openpa.cli",
                "serve",
                "--host",
                "127.0.0.1",
                "--port",
                "8799",
                "--only-named-hosted",
                "--owner-token-stdin"
            ]
        );
        assert!(!args.iter().any(|a| a.contains("<KEY>")), "no key in arguments");
        let envs: Vec<_> = cmd.get_envs().collect();
        assert!(envs.contains(&("OPENAI_API_KEY".as_ref(), Some("<KEY>".as_ref()))));
        assert!(envs.contains(&("OPENPA_EXIT_WITH_APP".as_ref(), Some("1".as_ref()))));
        for limit in [
            "OPENPA_MAX_TURNS",
            "OPENPA_MAX_SECONDS",
            "OPENPA_MAX_OUTPUT_TOKENS",
            "OPENPA_EARLY_DONE",
            "OPENPA_IDLE_DONE_CHECK",
        ] {
            assert!(
                !envs.iter().any(|(k, _)| *k == limit),
                "the app leaves the brain's limits alone: {limit}"
            );
        }
        assert!(
            envs.contains(&("OPENPA_OWNER_TOKEN".as_ref(), None)),
            "the token is never in the environment"
        );
    }

    #[test]
    fn a_non_loopback_brain_is_refused() {
        assert!(BrainManager::new("ws://example.com:8765/v1/session").is_err());
    }

    /// A stand-in Open PA brain: upgrades the probe, then closes it with 1008
    /// (`server/__init__.py`), as the client core's probe expects.
    fn stand_in_brain() -> (TcpListener, std::thread::JoinHandle<()>) {
        use tungstenite::protocol::frame::coding::CloseCode;
        let l = TcpListener::bind("127.0.0.1:0").unwrap();
        let serve = l.try_clone().unwrap();
        let t = std::thread::spawn(move || {
            while let Ok((s, _)) = serve.accept() {
                let Ok(mut ws) = tungstenite::accept(s) else { continue };
                let frame = tungstenite::protocol::CloseFrame {
                    code: CloseCode::Policy,
                    reason: "expected /v1/session".into(),
                };
                let _ = ws.close(Some(frame));
                let _ = ws.read();
                break;
            }
        });
        (l, t)
    }

    /// It could be another user's process: only a brain with our token gets the
    /// screen. As the Mac app (ForeignBrainTests.swift).
    #[test]
    fn a_brain_we_did_not_start_is_not_used_while_the_app_starts_its_own() {
        let (l, t) = stand_in_brain();
        let url = format!("ws://{}/v1/session", l.local_addr().unwrap());
        let mut m = BrainManager::new(&url).unwrap();
        match m.ensure(None, || panic!("no key is read for it"), &[], START_WAIT) {
            BrainStatus::Disconnected { detail } => assert!(detail.contains("did not start"), "{detail}"),
            other => panic!("{other:?}"),
        }
        drop(l);
        let _ = t.join();
    }

    #[test]
    fn a_running_openpa_brain_is_used_and_not_stopped() {
        let (l, t) = stand_in_brain();
        let url = format!("ws://{}/v1/session", l.local_addr().unwrap());
        let mut m = BrainManager::new(&url).unwrap();
        m.set_own_only(false); // the user turned automatic start off
        let st = m.ensure(
            None,
            || panic!("keys are not read when a brain already answers"),
            &[],
            START_WAIT,
        );
        assert_eq!(st, BrainStatus::Connected);
        assert!(m.owner().is_none(), "a brain we did not start proves nothing");
        m.shutdown();
        assert!(listening(l.local_addr().unwrap()), "someone else's brain stays");
        drop(l);
        let _ = t.join();
    }

    #[test]
    fn another_program_on_the_port_is_not_talked_to_and_our_brain_moves() {
        // A listener that is no brain (it never upgrades the probe).
        let other = TcpListener::bind("127.0.0.1:0").unwrap();
        let addr = other.local_addr().unwrap();
        let url = format!("ws://{addr}/v1/session");
        let mut m = BrainManager::new(&url).unwrap();
        match m.status() {
            BrainStatus::Disconnected { detail } => assert!(detail.contains("another program"), "{detail}"),
            other => panic!("{other:?}"),
        }
        // No Python to start: the place was chosen (the next port), and the reason is the missing brain.
        match m.ensure(None, || Ok(vec![]), &[], START_WAIT) {
            BrainStatus::Disconnected { detail } => assert!(detail.contains("OPENPA_BRAIN_PYTHON"), "{detail}"),
            other => panic!("{other:?}"),
        }
        assert_ne!(m.url(), url, "the brain's URL moved off the other program's port");
        assert!(m.moved_note().unwrap().contains("used by another program"));
        drop(other);
    }

    #[test]
    fn no_brain_and_no_python_says_so() {
        let url = format!("ws://{}/v1/session", free_addr());
        let mut m = BrainManager::new(&url).unwrap();
        match m.ensure(None, || Ok(vec![]), &[], START_WAIT) {
            BrainStatus::Disconnected { detail } => assert!(detail.contains("OPENPA_BRAIN_PYTHON")),
            other => panic!("{other:?}"),
        }
    }

    #[test]
    fn a_missing_program_names_only_the_program() {
        let env = vec![("OPENAI_API_KEY".to_string(), Secret::new("<KEY>"))];
        let cmd = command(Path::new("openpa-no-such-python"), silent_addr(), &env, &[]);
        let err = StartedBrain::start(cmd, silent_addr(), START_WAIT, None).err().unwrap();
        assert!(
            err.starts_with("cannot start the brain (openpa-no-such-python):"),
            "{err}"
        );
        assert!(!err.contains("<KEY>"));
    }

    #[cfg(unix)]
    fn sh(script: &str) -> Command {
        let mut cmd = Command::new("sh");
        cmd.args(["-c", script]);
        cmd
    }

    #[cfg(unix)]
    #[test]
    fn a_brain_that_exits_at_once_reports_its_output() {
        let addr = silent_addr();
        let err = StartedBrain::start(sh("echo oops >&2; exit 3"), addr, START_WAIT, None)
            .err()
            .unwrap();
        assert!(
            err.starts_with(&format!("the brain exited (exit code 3) before it listened on {addr}.")),
            "{err}"
        );
        assert!(err.contains("\nbrain: oops"), "{err}");
    }

    #[cfg(unix)]
    #[test]
    fn a_brain_windows_blocked_says_only_why() {
        let start = |script: &str| {
            StartedBrain::start(sh(script), silent_addr(), START_WAIT, None)
                .err()
                .unwrap()
        };
        let line = "Windows blocked a part of Open PA (_imaging.pyd)";
        assert_eq!(start(&format!("echo noise; echo 'error: {line}' >&2; exit 5")), line);
        assert!(start("exit 5").contains("exit code 5"), "no reason was printed");
    }

    #[test]
    fn the_numbers_are_the_brains() {
        let read = |p: &str| std::fs::read_to_string(format!("{}/../../../{p}", env!("CARGO_MANIFEST_DIR"))).unwrap();
        assert!(read("src/openpa/cli.py").contains(&format!("\nBLOCKED_EXIT = {BLOCKED_EXIT}\n")));
        let speech = read("src/openpa/audio/local_speech.py");
        let codes = speech
            .split("\nBLOCKED_CODES = {")
            .nth(1)
            .unwrap()
            .split('}')
            .next()
            .unwrap();
        let mut codes: Vec<i32> = codes.split(", ").map(|c| c.parse().unwrap()).collect();
        codes.sort();
        assert_eq!(codes, BLOCKED_CODES);
    }

    #[cfg(unix)]
    #[test]
    fn stopping_does_not_hang_on_a_child_that_keeps_the_output_open() {
        let mut child = sh("sleep 20 & exec sleep 20")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()
            .unwrap();
        let output = Arc::new(Mutex::new(Vec::new()));
        let readers = vec![read_lines(child.stdout.take().unwrap(), output.clone())];
        let mut b = StartedBrain { child, output, readers };
        std::thread::sleep(Duration::from_millis(500)); // let the shell start the second sleep
        let t = Instant::now();
        assert!(b.stop_within(Duration::from_millis(500)).unwrap().contains("output"));
        assert!(t.elapsed() < Duration::from_secs(5));
    }

    #[cfg(unix)]
    #[test]
    fn a_silent_brain_is_stopped_after_the_wait() {
        let t = Instant::now();
        let err = StartedBrain::start(sh("exec sleep 30"), silent_addr(), Duration::from_millis(400), None)
            .err()
            .unwrap();
        assert!(
            err.contains("did not listen") && err.ends_with("It printed nothing."),
            "{err}"
        );
        assert!(t.elapsed() < Duration::from_secs(10));
    }

    /// freefall 2275: the token is the first line on stdin, and the pipe stays
    /// open after it, since its end tells the brain that this program is gone.
    #[cfg(unix)]
    #[test]
    fn the_brain_reads_its_owner_token_from_stdin() {
        let addr = free_addr();
        let script = format!(
            "exec python3 -c 'import socket, sys; print(\"note: got\", sys.stdin.readline().strip(), flush=True); \
             s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); \
             s.bind((\"127.0.0.1\", {})); s.listen(); sys.stdin.read()'",
            addr.port()
        );
        let token = OwnerToken::from_string(&"a".repeat(64));
        let mut brain = StartedBrain::start(sh(&script), addr, Duration::from_secs(20), Some(&token)).unwrap();
        std::thread::sleep(Duration::from_millis(500));
        assert!(brain.exited().is_none(), "its stdin was closed");
        assert!(brain.printed().contains(&format!("note: got {}", token.expose())));
    }

    #[cfg(unix)]
    fn listener_script(addr: SocketAddr, tail: &str) -> Command {
        sh(&format!(
            "exec python3 -c 'import socket,sys,time; s=socket.socket(); \
             s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind((\"127.0.0.1\", {})); s.listen(); {tail}'",
            addr.port()
        ))
    }

    #[cfg(unix)]
    #[test]
    fn a_started_brain_is_reported_and_stopped_on_shutdown() {
        let addr = free_addr();
        let mut b = StartedBrain::start(
            listener_script(addr, "time.sleep(60)"),
            addr,
            Duration::from_secs(20),
            None,
        )
        .unwrap();
        assert!(b.exited().is_none());
        drop(b);
        assert!(!listening(addr));
    }

    #[cfg(unix)]
    #[test]
    fn a_brain_that_dies_while_the_app_runs_is_reported() {
        let addr = free_addr();
        let mut b = StartedBrain::start(
            listener_script(
                addr,
                "time.sleep(1); print(\"error: boom\", file=sys.stderr); sys.exit(4)",
            ),
            addr,
            Duration::from_secs(20),
            None,
        )
        .unwrap();
        let deadline = Instant::now() + Duration::from_secs(20);
        let why = loop {
            if let Some(w) = b.exited() {
                break w;
            }
            assert!(Instant::now() < deadline);
            std::thread::sleep(Duration::from_millis(100));
        };
        assert_eq!(
            why,
            "the brain exited (exit code 4) while the app ran. Its output:\nbrain: error: boom"
        );
    }
}
