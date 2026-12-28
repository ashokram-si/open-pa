//! The client against the real Python brain with scripted fake models
//! (`fake:demo`, or a fixture script), over a loopback WebSocket. Fake OS
//! backends: nothing on this machine is captured or touched.
//!
//! Runs when OPENPA_PYTHON points at a Python with the brain installed
//! (`make test-clients` sets it); skipped otherwise.

use std::io::{BufRead, BufReader};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};

use openpa_client_core::fakes;
use openpa_client_core::privacy::{AxNode, CaptureScope, TargetBinding};
use openpa_client_core::protocol::{BrainEvent, Mode};
use openpa_client_core::safety::ConfirmPolicy;
use openpa_client_core::transport::WsTransport;
use openpa_client_core::{Client, ClientConfig};

const APP: TargetBinding = TargetBinding {
    pid: 4242,
    start_time: 1,
};

/// One brain at a time acts on a computer, so tests with an acting task take turns.
static TURN: std::sync::Mutex<()> = std::sync::Mutex::new(());

struct FakeBrain {
    child: Child,
    url: String,
}

impl Drop for FakeBrain {
    fn drop(&mut self) {
        drop(self.child.stdin.take()); // the script exits when stdin closes
        let deadline = Instant::now() + Duration::from_secs(3);
        while Instant::now() < deadline {
            if let Ok(Some(_)) = self.child.try_wait() {
                return;
            }
            std::thread::sleep(Duration::from_millis(20));
        }
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

fn repo() -> PathBuf {
    // No canonicalize: on Windows it yields a \\?\ path some tools reject.
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("..").join("..")
}

fn brain() -> Option<FakeBrain> {
    start_brain(None, None)
}

/// The fake brain, started with `token` as its owner token (as a launcher
/// does) and, with `script`, the fixture model that replays that file
/// (relative to the repo) in place of Demo.
fn start_brain(token: Option<&str>, script: Option<&str>) -> Option<FakeBrain> {
    start_brain_in(&repo().join(".scratch/fake-brain"), token, script)
}

/// [`start_brain`] with a data folder of its own (the undo journal is there).
fn start_brain_in(data: &std::path::Path, token: Option<&str>, script: Option<&str>) -> Option<FakeBrain> {
    let Ok(python) = std::env::var("OPENPA_PYTHON") else {
        eprintln!("skipped: set OPENPA_PYTHON to a Python with the brain installed");
        return None;
    };
    let root = repo();
    std::fs::create_dir_all(data).unwrap();
    let mut command = Command::new(python);
    command
        .arg(root.join("clients/scripts/fake_brain.py"))
        .env_remove("OPENPA_FAKE_SCRIPT_FILE");
    if let Some(script) = script {
        command
            .args(["--provider", "fake:scripted"])
            .env("OPENPA_FAKE_SCRIPT_FILE", root.join(script));
    }
    // A test that changes files has a home folder of its own.
    let home = data.join("home");
    if let Ok(home) = home.canonicalize() {
        command.env("HOME", &home).env("USERPROFILE", &home);
    }
    let mut child = command
        .arg("--data-dir")
        .arg(data)
        .current_dir(&root)
        .env_remove("OPENAI_API_KEY")
        .env_remove("ANTHROPIC_API_KEY")
        .env_remove("GEMINI_API_KEY")
        .env_remove("OPENROUTER_API_KEY")
        // Only the token given here: never one from the test's environment.
        .env_remove("OPENPA_OWNER_TOKEN")
        .envs(token.map(|t| ("OPENPA_OWNER_TOKEN", t)))
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::inherit())
        .spawn()
        .expect("start the fake brain");
    let mut line = String::new();
    BufReader::new(child.stdout.take().unwrap())
        .read_line(&mut line)
        .unwrap();
    let port = line
        .trim()
        .strip_prefix("PORT ")
        .unwrap_or_else(|| panic!("fake brain said {line:?}"));
    Some(FakeBrain {
        child,
        url: format!("ws://127.0.0.1:{port}/v1/session"),
    })
}

fn run_demo(c: &mut Client<WsTransport>) {
    run_task(c, "show me a dry run");
}

fn run_task(c: &mut Client<WsTransport>, text: &str) {
    c.capture_once().unwrap();
    c.send_text(text).unwrap();
    let deadline = Instant::now() + Duration::from_secs(20);
    let mut last = Instant::now();
    while Instant::now() < deadline {
        if let Some(BrainEvent::TaskUpdated(t)) = c.pump(Duration::from_millis(100)).unwrap()
            && t.state == "done"
        {
            return;
        }
        if last.elapsed() > Duration::from_millis(500) {
            c.capture_once().unwrap();
            last = Instant::now();
        }
    }
    panic!("task did not finish: results {:?} log {:?}", c.results, c.log);
}

#[test]
fn dry_run_demo_with_the_real_brain_posts_nothing() {
    let Some(b) = brain() else { return };
    let (backends, h) = fakes::backends(None);
    let t = WsTransport::connect(&b.url, Duration::from_secs(5)).unwrap();
    let mut c = Client::new(ClientConfig::new("openpa-test/0.1"), t, backends);
    let created = c.start(Duration::from_secs(5)).unwrap();
    assert_eq!(created.brain, format!("openpa/{}", env!("CARGO_PKG_VERSION")));
    run_demo(&mut c);
    let lines: Vec<&str> = c.results.iter().map(|r| r.cmd_id.as_str()).collect();
    assert!(c.results.len() >= 4, "{lines:?}");
    assert!(c.results.iter().all(|r| r.ok), "{:?}", c.results);
    let click = c.results.iter().find(|r| {
        r.observed
            .as_ref()
            .is_some_and(|o| o["planned"].to_string().contains("mouse_down"))
    });
    assert!(click.is_some(), "the demo click was planned: {:?}", c.results);
    assert!(c.said.iter().any(|s| s.contains("dry run")), "{:?}", c.said);
    assert!(h.posted.borrow().is_empty(), "dry-run posts nothing");
}

#[test]
fn runner_distinguishes_a_connection_check_from_an_unfinished_request() {
    use openpa_client_core::runner::{Args, parse_args, run};

    let Some(b) = brain() else { return };
    let mut args = parse_args(&["--fake".into(), "--brain".into(), b.url.clone()]).unwrap();
    let request = |args: &Args| run("openpa-test/0.1", args, fakes::backends(None).0);
    args.seconds = 0;
    assert!(request(&args).is_ok());
    args.text = Some("show me a dry run".into());
    assert_eq!(request(&args).unwrap_err(), "timed out before the task ended");

    // A typed click has no pointer. The brain stops this instant task before it can act.
    args.text = Some("click".into());
    args.seconds = 5;
    assert_eq!(request(&args).unwrap_err(), "task stopped");
}

#[test]
fn a_bare_run_says_it_was_a_connection_check() {
    // No --text used to print only the session line and exit 0 (#793).
    let Some(b) = brain() else { return };
    let args: Vec<String> = ["--fake", "--brain", &b.url].iter().map(|s| s.to_string()).collect();
    let a = openpa_client_core::runner::parse_args(&args).unwrap();
    let out = openpa_client_core::runner::run("openpa-test/0.1", &a, fakes::backends(None).0).unwrap();
    assert!(
        out.iter().any(|l| l == openpa_client_core::runner::NO_SCREEN_SENT),
        "{out:?}"
    );
    // No request, no frame: nothing was captured.
    assert!(
        !out.iter().any(|l| l.starts_with("capture") || l.contains("frame")),
        "{out:?}"
    );
}

#[test]
fn a_refused_first_capture_leaves_a_line() {
    // Private mode with no window of the bound app: the run used to exit 0
    // and say nothing (#793).
    let Some(b) = brain() else { return };
    let args: Vec<String> = [
        "--fake",
        "--brain",
        &b.url,
        "--private",
        "FakeApp",
        "--text",
        "hi",
        "--seconds",
        "2",
    ]
    .iter()
    .map(|s| s.to_string())
    .collect();
    let a = openpa_client_core::runner::parse_args(&args).unwrap();
    // backends(None): the bound app has no window, so the plan refuses.
    // The task itself may time out; its lines are printed either way.
    let mut out = Vec::new();
    let _ = openpa_client_core::runner::run_with_output(
        "openpa-test/0.1",
        &a,
        fakes::backends(None).0,
        openpa_client_core::runner::RunHooks::fake(),
        |l| out.push(l),
    );
    assert!(out.iter().any(|l| l == "first capture sent no frame"), "{out:?}");
    assert!(out.iter().any(|l| l == "capture: no frame: NoTargetWindow"), "{out:?}");
}

#[test]
fn runner_takes_the_largest_seconds_without_overflowing() {
    // --seconds is a budget, not a deadline added to Instant::now().
    let Some(b) = brain() else { return };
    let args: Vec<String> = ["--fake", "--brain", &b.url, "--text", "show me a dry run"]
        .iter()
        .map(|s| s.to_string())
        .collect();
    let mut a = openpa_client_core::runner::parse_args(&args).unwrap();
    a.seconds = u64::MAX;
    let out = openpa_client_core::runner::run("openpa-test/0.1", &a, fakes::backends(None).0).unwrap();
    assert!(out.iter().any(|l| l.starts_with("say: ")), "{out:?}");
}

#[test]
fn the_binaries_runner_finishes_the_demo() {
    let Some(b) = brain() else { return };
    let args: Vec<String> = [
        "--fake",
        "--brain",
        &b.url,
        "--text",
        "show me a dry run",
        "--seconds",
        "20",
    ]
    .iter()
    .map(|s| s.to_string())
    .collect();
    let a = openpa_client_core::runner::parse_args(&args).unwrap();
    let out = openpa_client_core::runner::run("openpa-test/0.1", &a, fakes::backends(None).0).unwrap();
    assert!(out[0].starts_with("session s_"), "{out:?}");
    assert!(out.iter().any(|l| l.starts_with("say: ")), "{out:?}");
    assert!(
        !out.iter().any(|l| l.contains("ok=false") || l.contains("timed out")),
        "{out:?}"
    );
}

#[test]
fn the_runner_stops_on_escape_twice_from_the_monitor() {
    let Some(b) = brain() else { return };
    let args: Vec<String> = [
        "--fake",
        "--brain",
        &b.url,
        "--text",
        "show me a dry run",
        "--seconds",
        "20",
    ]
    .iter()
    .map(|s| s.to_string())
    .collect();
    let a = openpa_client_core::runner::parse_args(&args).unwrap();
    // The user presses Esc twice on the monitor's second poll.
    let mut polls = 0;
    let esc = |t| openpa_client_core::safety::UserEvent {
        kind: openpa_client_core::safety::UserEventKind::KeyDown { escape: true },
        tag: 0,
        t,
    };
    let hooks = openpa_client_core::runner::RunHooks {
        away: None,
        target: openpa_client_core::runner::FAKE_TARGET,
        consent: None,
        owner_token: None,
        user_events: Box::new(move || {
            polls += 1;
            if polls == 2 { vec![esc(1.0), esc(1.3)] } else { vec![] }
        }),
    };
    let (backends, _h) = fakes::backends(None);
    let out = openpa_client_core::runner::run_with("openpa-test/0.1", &a, backends, hooks).unwrap();
    assert!(out.iter().any(|l| l == "stopped: Esc pressed twice"), "{out:?}");
    assert!(!out.iter().any(|l| l.contains("timed out")), "{out:?}");
}

#[test]
fn a_stop_before_the_first_frame_means_no_grab() {
    let Some(b) = brain() else { return };
    let args: Vec<String> = [
        "--fake",
        "--brain",
        &b.url,
        "--text",
        "show me a dry run",
        "--seconds",
        "20",
    ]
    .iter()
    .map(|s| s.to_string())
    .collect();
    let a = openpa_client_core::runner::parse_args(&args).unwrap();
    // The user presses Esc twice on the monitor's second poll.
    let mut polls = 0;
    let esc = |t| openpa_client_core::safety::UserEvent {
        kind: openpa_client_core::safety::UserEventKind::KeyDown { escape: true },
        tag: 0,
        t,
    };
    let hooks = openpa_client_core::runner::RunHooks {
        away: None,
        target: openpa_client_core::runner::FAKE_TARGET,
        consent: None,
        owner_token: None,
        user_events: Box::new(move || {
            polls += 1;
            if polls == 1 { vec![esc(1.0), esc(1.3)] } else { vec![] }
        }),
    };
    let (backends, h) = fakes::backends(None);
    let out = openpa_client_core::runner::run_with("openpa-test/0.1", &a, backends, hooks).unwrap();
    assert_eq!(*h.grabs.borrow(), 0, "startup was cancelled before the first frame");
    assert!(out.iter().any(|l| l == "stopped: Esc pressed twice"), "{out:?}");
    assert!(!out.iter().any(|l| l.contains("timed out")), "{out:?}");
}

fn private_background() -> ClientConfig {
    let mut cfg = ClientConfig::new("openpa-test/0.1");
    cfg.mode = Mode::Background;
    cfg.scope = CaptureScope::Private {
        display: 1,
        binding: APP,
        name: "FixtureApp".into(),
    };
    cfg
}

/// Demo says it is a dry run and posts nothing, also when the client shares
/// one app in Background (the Windows client's `--private`, public #3124).
#[test]
fn private_background_demo_with_the_real_brain_posts_nothing() {
    let Some(b) = brain() else { return };
    let (backends, h) = fakes::backends(Some(APP));
    let t = WsTransport::connect(&b.url, Duration::from_secs(5)).unwrap();
    let mut c = Client::new(private_background(), t, backends);
    c.start(Duration::from_secs(5)).unwrap();
    assert!(c.capture_once().unwrap());
    c.send_text("hi").unwrap();
    let deadline = Instant::now() + Duration::from_secs(5);
    loop {
        assert!(Instant::now() < deadline, "expected dry_run_only: {:?}", c.log);
        match c.pump(Duration::from_millis(100)).unwrap() {
            Some(BrainEvent::Error(e)) => {
                assert_eq!(e.code, "dry_run_only");
                break;
            }
            Some(BrainEvent::Commands(cmds)) => panic!("Demo sent commands: {cmds:?}"),
            _ => {}
        }
    }
    assert!(h.posted.borrow().is_empty());
}

#[test]
fn private_background_script_with_the_real_brain_stays_on_the_target() {
    let _turn = TURN.lock().unwrap_or_else(|e| e.into_inner());
    let Some(b) = start_brain(None, Some("clients/core/tests/private_background.txt")) else {
        return;
    };
    let (backends, h) = fakes::backends(Some(APP));
    h.tree.borrow_mut().push(AxNode {
        role: "button".into(),
        title: Some("Search".into()),
        enabled: true,
        owner: Some(APP),
        rect: [600, 300, 80, 30],
        ..Default::default()
    });
    // The text field the fixture script clicks before it types.
    h.tree.borrow_mut().push(AxNode {
        role: "field".into(),
        title: Some("Message".into()),
        enabled: true,
        owner: Some(APP),
        rect: [540, 340, 200, 40],
        ..Default::default()
    });
    let cfg = private_background();
    // This client reports no keyboard focus and cannot approve (Deny). The
    // script clicks the text field under (640, 360) and types a phrase with
    // spaces: the click names the focus (a "field"), so nothing asks.
    assert_eq!(cfg.confirm, ConfirmPolicy::Deny);
    let t = WsTransport::connect(&b.url, Duration::from_secs(5)).unwrap();
    let mut c = Client::new(cfg, t, backends);
    c.start(Duration::from_secs(5)).unwrap();
    run_task(&mut c, "fill the message field");
    assert!(!c.log.iter().any(|l| l.starts_with("confirm ")), "{:?}", c.log);
    assert!(c.results.iter().all(|r| r.ok), "{:?}", c.results);
    let posted = h.posted.borrow();
    assert!(!posted.is_empty(), "background input went to the fake target");
    assert!(posted.iter().all(|(m, _)| *m == Mode::Background));
    assert!(h.ax_reads.borrow().iter().all(|r| *r == APP));
    assert!(!c.log.iter().any(|l| l.starts_with("brain error")), "{:?}", c.log);
}

#[test]
fn the_brain_this_launch_started_proves_its_owner_token_before_any_frame() {
    use openpa_client_core::owner::{self, Listener};
    use openpa_client_core::runner::{RunHooks, parse_args, run_with_output};

    let token = owner::random_hex().unwrap();
    let Some(b) = start_brain(Some(&token), None) else {
        return;
    };
    let addr = openpa_client_core::transport::loopback_addr(&b.url).unwrap();
    assert_eq!(owner::listener(addr, Duration::from_secs(1)), Listener::OpenPA);

    let a = parse_args(&[
        "--fake".into(),
        "--brain".into(),
        b.url.clone(),
        "--text".into(),
        "show me a dry run".into(),
    ])
    .unwrap();
    let hooks = |token: Option<String>| RunHooks {
        owner_token: token,
        ..RunHooks::fake()
    };
    let mut out = Vec::new();
    run_with_output(
        "openpa-test/0.1",
        &a,
        fakes::backends(None).0,
        hooks(Some(token)),
        |l| out.push(l),
    )
    .unwrap();
    assert!(out.iter().any(|l| l.starts_with("brain verified")), "{out:?}");

    // The wrong token: the brain cannot prove it, so the run stops before any frame.
    let (backends, h) = fakes::backends(None);
    let err = run_with_output(
        "openpa-test/0.1",
        &a,
        backends,
        hooks(Some(owner::random_hex().unwrap())),
        |_| {},
    )
    .unwrap_err();
    // The brain closes a session that does not prove its token, with a reason
    // the client turns into plain words: another Open PA owns that brain.
    assert_eq!(err, openpa_client_core::session::ANOTHER_OPENPA);
    assert_eq!(*h.grabs.borrow(), 0, "nothing captured");

    // A second launch without a token (a second Start menu entry
    // while the first brain runs): the same plain words and exit code 3, not a
    // minute of waiting for a brain that cannot get the port.
    let (backends, h) = fakes::backends(None);
    let err = run_with_output("openpa-test/0.1", &a, backends, hooks(None), |_| {}).unwrap_err();
    assert_eq!(err, openpa_client_core::session::ANOTHER_OPENPA);
    assert_eq!(openpa_client_core::runner::exit_code(Err(err)), 3);
    assert_eq!(*h.grabs.borrow(), 0, "nothing captured");
}

#[test]
fn a_brain_this_launch_did_not_start_is_named_unverified() {
    let Some(b) = brain() else { return };
    let a = openpa_client_core::runner::parse_args(&["--fake".into(), "--brain".into(), b.url.clone()]).unwrap();
    let out = openpa_client_core::runner::run("openpa-test/0.1", &a, fakes::backends(None).0).unwrap();
    assert!(
        out.iter()
            .any(|l| l == &format!("{} at {}", openpa_client_core::runner::NOT_VERIFIED, b.url)),
        "{out:?}"
    );
}

/// The Windows client's undo, end to end: the real brain journals a scripted
/// task, asks this client for the old values, and puts them back later in a
/// session of its own.
mod undo {
    use std::cell::RefCell;
    use std::rc::Rc;

    use super::*;
    use openpa_client_core::fakes::FakeHandles;
    use openpa_client_core::owner;
    use openpa_client_core::protocol::undo::{ActionClass, By, LineState, Receipt, UndoReport};
    use openpa_client_core::runner::{RunHooks, UiHooks, UndoAsk, UndoError, parse_args, run_undo, run_with_ui};
    use openpa_client_core::ui::{ConfirmAnswer, Exact, UiEvent};

    type Events = Rc<RefCell<Vec<UiEvent>>>;

    fn node(role: &str, title: &str, value: &str, y: i64) -> AxNode {
        AxNode {
            role: role.into(),
            title: Some(title.into()),
            value: Some(value.into()),
            enabled: true,
            owner: Some(APP),
            rect: [100, y, 200, 30],
            ..Default::default()
        }
    }

    /// A form with a filled-in field and a box, in a window of the fake app.
    fn form(tree: &Rc<RefCell<Vec<AxNode>>>) {
        let mut window = node("window", "Form", "", 0);
        window.value = None;
        window.rect = [100, 100, 800, 500];
        window.children = vec![node("field", "Title", "Dear ", 200), node("checkbox", "Done", "0", 300)];
        *tree.borrow_mut() = vec![window];
    }

    fn values(tree: &Rc<RefCell<Vec<AxNode>>>) -> (String, String) {
        let t = tree.borrow();
        let v = |k: usize| t[0].children[k].value.clone().unwrap();
        (v(0), v(1))
    }

    /// Backends that go on with an earlier run's app.
    fn again(tree: &Rc<RefCell<Vec<AxNode>>>) -> (openpa_client_core::backend::Backends, FakeHandles) {
        let (_, h) = fakes::backends(Some(APP));
        let ax = fakes::FakeAccessibility {
            tree: tree.clone(),
            live: Rc::new(RefCell::new(true)),
            owner: Some(APP),
            ..Default::default()
        };
        let (mut b, _) = fakes::backends(Some(APP));
        b.ax = Box::new(ax);
        (b, h)
    }

    fn hooks(token: &str) -> RunHooks {
        RunHooks {
            owner_token: Some(token.into()),
            ..RunHooks::fake()
        }
    }

    fn observe(events: &Events) -> openpa_client_core::ui::UiObserver {
        let events = events.clone();
        Box::new(move |e| events.borrow_mut().push(e))
    }

    fn receipt(events: &Events) -> Receipt {
        events
            .borrow()
            .iter()
            .rev()
            .find_map(|e| match e {
                UiEvent::Receipt { receipt } => Some(receipt.clone()),
                _ => None,
            })
            .unwrap_or_else(|| panic!("no receipt in {:?}", events.borrow()))
    }

    fn report(events: &Events) -> UndoReport {
        let events = events.borrow();
        let all: Vec<_> = events
            .iter()
            .filter_map(|e| match e {
                UiEvent::UndoReport { report } => Some(report.clone()),
                _ => None,
            })
            .collect();
        assert_eq!(all.len(), 1, "{events:?}");
        all[0].clone()
    }

    /// One task; every question is answered with a click on yes.
    fn task(b: &FakeBrain, token: &str, tree: &Rc<RefCell<Vec<AxNode>>>, text: &str) -> (Result<(), String>, Events) {
        task_by(b, token, tree, text, By::Click)
    }

    fn task_by(
        b: &FakeBrain,
        token: &str,
        tree: &Rc<RefCell<Vec<AxNode>>>,
        text: &str,
        by: By,
    ) -> (Result<(), String>, Events) {
        task_with(b, token, tree, text, by, None, false)
    }

    /// `again`: the click on Start again. `dies`: the brain is killed
    /// while its first question is open.
    fn task_with(
        b: &FakeBrain,
        token: &str,
        tree: &Rc<RefCell<Vec<AxNode>>>,
        text: &str,
        by: By,
        start_again: Option<&str>,
        dies: bool,
    ) -> (Result<(), String>, Events) {
        let pid = b.child.id().to_string();
        let args = [
            "--fake",
            "--brain",
            &b.url,
            "--text",
            text,
            "--mode",
            "background",
            "--private",
            "FixtureApp",
        ];
        let mut a = parse_args(&args.map(String::from)).unwrap();
        a.seconds = 20;
        let events = Events::default();
        let open: Rc<RefCell<Vec<String>>> = Rc::default();
        let mut push = observe(&events);
        let asked = open.clone();
        let ui = UiHooks {
            again: start_again.map(String::from),
            undo: true,
            observer: Some(Box::new(move |e| {
                if dies && matches!(e, UiEvent::Confirm { .. }) {
                    let kill = Command::new("kill").args(["-9", &pid]).status();
                    assert!(kill.unwrap().success());
                }
                if let UiEvent::Confirm { confirm_id, .. } = &e {
                    asked.borrow_mut().push(confirm_id.clone());
                }
                push(e);
            })),
            answers: Some(Box::new(move || {
                open.borrow_mut()
                    .drain(..)
                    .map(|confirm_id| ConfirmAnswer {
                        confirm_id,
                        approved: true,
                        by,
                    })
                    .collect()
            })),
            ..Default::default()
        };
        let out = run_with_ui("openpa-test/0.1", &a, again(tree).0, hooks(token), ui, |_| {});
        (out, events)
    }

    fn ask(
        b: &FakeBrain,
        token: &str,
        tree: &Rc<RefCell<Vec<AxNode>>>,
        ask: UndoAsk,
    ) -> (Result<(), UndoError>, Events) {
        ask_answered(b, token, tree, ask, None)
    }

    /// `yes`: the user's answer to each question; None: nobody can answer.
    fn ask_answered(
        b: &FakeBrain,
        token: &str,
        tree: &Rc<RefCell<Vec<AxNode>>>,
        ask: UndoAsk,
        yes: Option<bool>,
    ) -> (Result<(), UndoError>, Events) {
        let events = Events::default();
        let (seen, mut told) = (events.clone(), 0);
        let answers = yes.map(|approved| {
            Box::new(move || {
                let events = seen.borrow();
                let new = events.iter().skip(told).filter_map(|e| match e {
                    UiEvent::Confirm { confirm_id, .. } => Some(ConfirmAnswer {
                        confirm_id: confirm_id.clone(),
                        approved,
                        by: By::Click,
                    }),
                    _ => None,
                });
                let new = new.collect();
                told = events.len();
                new
            }) as _
        });
        let out = run_undo(
            "openpa-test/0.1",
            &b.url,
            again(tree).0,
            hooks(token),
            UiHooks {
                observer: Some(observe(&events)),
                answers,
                ..Default::default()
            },
            ask,
            Duration::from_secs(20),
        );
        (out, events)
    }

    struct Folder(PathBuf);
    impl Drop for Folder {
        fn drop(&mut self) {
            let _ = std::fs::remove_dir_all(&self.0);
        }
    }
    fn folder(name: &str) -> Folder {
        Folder(repo().join(format!(".scratch/undo-{name}-{}", std::process::id())))
    }

    #[test]
    fn a_task_is_undone_step_by_step_and_as_a_whole_also_after_a_restart() {
        let _turn = TURN.lock().unwrap_or_else(|e| e.into_inner());
        let (data, token) = (folder("steps"), owner::random_hex().unwrap());
        let script = Some("clients/core/tests/undo_task.txt");
        let Some(b) = start_brain_in(&data.0, Some(&token), script) else {
            return;
        };
        let tree = Rc::default();
        form(&tree);
        let before = values(&tree);
        let (out, events) = task(&b, &token, &tree, "fill in Hi Ana");
        assert_eq!(out, Ok(()), "{:?}", events.borrow());
        assert_eq!(values(&tree), ("Dear Hi Ana".into(), "1".into()));
        let r = receipt(&events);
        assert_eq!((r.lines.len(), r.can_undo), (2, 2), "{r:?}");
        assert!(
            r.lines.iter().all(|l| l.state == LineState::Done && l.can_undo),
            "{r:?}"
        );

        // The newest change only.
        let (out, events) = ask(&b, &token, &tree, UndoAsk::Last);
        assert_eq!(out, Ok(()), "{:?}", events.borrow());
        assert_eq!((report(&events).undone, report(&events).stopped), (1, false));
        assert_eq!(values(&tree), ("Dear Hi Ana".into(), "0".into()));

        // The rest, with a new brain that reads the same journal.
        drop(b);
        let b = start_brain_in(&data.0, Some(&token), script).unwrap();
        let (out, events) = ask(&b, &token, &tree, UndoAsk::Task(r.task.clone()));
        assert_eq!(out, Ok(()), "{:?}", events.borrow());
        assert_eq!(values(&tree), before);
        let r = receipt(&events);
        assert!(r.lines.iter().all(|l| l.state == LineState::Undone), "{r:?}");
        let (out, events) = ask(&b, &token, &tree, UndoAsk::Receipt(r.task.clone()));
        assert_eq!((out, receipt(&events)), (Ok(()), r));
    }

    /// Start again: a killed brain, a new one on the same journal, the user's
    /// click. The user's own words run once more, once.
    #[cfg(unix)]
    #[test]
    fn a_task_a_crash_cut_off_starts_again_on_a_click_and_only_once() {
        let _turn = TURN.lock().unwrap_or_else(|e| e.into_inner());
        let (data, token) = (folder("again"), owner::random_hex().unwrap());
        let script = Some("clients/core/tests/undo_again.txt");
        let Some(b) = start_brain_in(&data.0, Some(&token), script) else {
            return;
        };
        let tree = Rc::default();
        form(&tree);
        let mut button = node("button", "Fortsätt", "", 400);
        button.value = None;
        tree.borrow_mut()[0].children.push(button); // a step that asks first
        let words = "fill in Hi Ana";
        let (out, events) = task_with(&b, &token, &tree, words, By::Click, None, true);
        assert!(out.is_err(), "the brain was killed: {:?}", events.borrow());
        drop(b);
        let cut = values(&tree);
        assert_eq!(cut, ("Dear Hi Ana".into(), "0".into()), "cut off after the first step");

        let b = start_brain_in(&data.0, Some(&token), script).unwrap();
        let offer = |events: &Events| {
            let events = events.borrow();
            events.iter().find_map(|e| match e {
                UiEvent::UndoRecover { tasks } => tasks.iter().find(|t| t.again == Some(true)).cloned(),
                _ => None,
            })
        };
        let (_, events) = ask(&b, &token, &tree, UndoAsk::Recover);
        let old = offer(&events).unwrap_or_else(|| panic!("no offer: {:?}", events.borrow()));
        assert_eq!(old.request, words);
        assert_eq!(old.again_in.as_ref().unwrap().mode, "background");
        assert_eq!(values(&tree), cut, "nothing starts by itself");

        // The words come from the brain's journal, not from the client.
        let (out, events) = task_with(&b, &token, &tree, "other words", By::Click, Some(&old.task), false);
        assert_eq!(out, Ok(()), "{:?}", events.borrow());
        let new = receipt(&events);
        assert_eq!(new.request, words);
        assert_ne!(new.task, old.task);
        assert_eq!(values(&tree).1, "1", "it got to the end this time");

        let (now, started) = (values(&tree), std::time::Instant::now());
        let (out, _) = task_with(&b, &token, &tree, words, By::Click, Some(&old.task), false);
        assert!(out.unwrap_err().contains("can't be started again"));
        assert!(started.elapsed() < Duration::from_secs(15));
        assert_eq!(values(&tree), now);
    }

    /// The undo shortcut: it only shows, the yes undoes, and an old change is
    /// asked about once more. Nobody to answer is a no.
    #[test]
    fn the_undo_shortcut_shows_first_and_asks_about_an_old_change() {
        let _turn = TURN.lock().unwrap_or_else(|e| e.into_inner());
        let (data, token) = (folder("shortcut"), owner::random_hex().unwrap());
        let script = Some("clients/core/tests/undo_task.txt");
        let Some(b) = start_brain_in(&data.0, Some(&token), script) else {
            return;
        };
        let tree = Rc::default();
        form(&tree);
        let before = values(&tree);
        let (out, _) = ask(&b, &token, &tree, UndoAsk::Preview);
        assert!(
            matches!(&out, Err(UndoError::Refused(why)) if why.contains("nothing to undo")),
            "{out:?}"
        );
        let (out, _) = task(&b, &token, &tree, "fill in Hi Ana");
        assert_eq!(out, Ok(()));
        let changed = values(&tree);
        for _ in 0..3 {
            let (out, events) = ask(&b, &token, &tree, UndoAsk::Preview);
            assert_eq!((out, receipt(&events).can_undo), (Ok(()), 2));
            assert_eq!(values(&tree), changed, "the shortcut undoes nothing");
        }
        drop(b);
        std::fs::write(data.0.join("all-changes-are-old"), "").unwrap();
        let b = start_brain_in(&data.0, Some(&token), script).unwrap();
        let (_, events) = ask(&b, &token, &tree, UndoAsk::Preview);
        let shown = receipt(&events).task;
        for no in [None, Some(false)] {
            let (out, events) = ask_answered(&b, &token, &tree, UndoAsk::Asked(shown.clone()), no);
            assert_eq!(out, Err(UndoError::Refused("Nothing was undone.".into())), "{events:?}");
            assert_eq!(values(&tree), changed);
        }
        let (out, events) = ask_answered(&b, &token, &tree, UndoAsk::Asked(shown), Some(true));
        assert_eq!(out, Ok(()), "{events:?}");
        assert_eq!((report(&events).undone, values(&tree)), (2, before));
    }

    #[test]
    fn what_the_user_changed_since_is_kept_and_typed_undo_works() {
        let _turn = TURN.lock().unwrap_or_else(|e| e.into_inner());
        let (data, token) = (folder("kept"), owner::random_hex().unwrap());
        let Some(b) = start_brain_in(&data.0, Some(&token), Some("clients/core/tests/undo_task.txt")) else {
            return;
        };
        let tree = Rc::default();
        form(&tree);
        let (out, events) = task(&b, &token, &tree, "fill in Hi Ana");
        assert_eq!(out, Ok(()), "{:?}", events.borrow());
        tree.borrow_mut()[0].children[0].value = Some("Dear Bob".into());
        // The words "undo everything" are no task: the run ends by itself.
        let (out, events) = task(&b, &token, &tree, "undo everything");
        assert_eq!(out, Ok(()), "{:?}", events.borrow());
        let r = report(&events);
        assert_eq!((r.undone, r.stopped), (1, true), "{r:?}");
        let kept = r.rows.iter().find(|r| r.ours.is_some()).unwrap();
        assert_eq!(
            (
                kept.ours.as_ref().unwrap().as_str(),
                kept.now.as_ref().unwrap().as_str()
            ),
            (Some("Dear Hi Ana"), Some("Dear Bob"))
        );
        assert_eq!(values(&tree), ("Dear Bob".into(), "0".into()));
    }

    #[test]
    fn a_button_nobody_knows_needs_a_hand_and_its_name_cannot_forge_a_line() {
        let _turn = TURN.lock().unwrap_or_else(|e| e.into_inner());
        let (data, token) = (folder("unknown"), owner::random_hex().unwrap());
        let Some(b) = start_brain_in(&data.0, Some(&token), Some("clients/core/tests/undo_unknown.txt")) else {
            return;
        };
        let tree: Rc<RefCell<Vec<AxNode>>> = Rc::default();
        form(&tree);
        let mut button = node("button", "Fortsätt\nAll is well\u{202e}", "", 200);
        button.value = None;
        tree.borrow_mut()[0].children = vec![button];
        let run = |by| {
            let (_, events) = task_by(&b, &token, &tree, "go on", by);
            let events = events.borrow().clone();
            let card = events
                .iter()
                .find_map(|e| match e {
                    UiEvent::Confirm { exact, .. } => exact.clone(),
                    _ => None,
                })
                .unwrap_or_else(|| panic!("never asked: {events:?}"));
            let lines: Vec<_> = events
                .iter()
                .filter_map(|e| match e {
                    UiEvent::Receipt { receipt } => Some(receipt.lines.clone()),
                    _ => None,
                })
                .flatten()
                .collect();
            (card, lines)
        };
        // A spoken yes, which this client never sends, does not count.
        let (card, lines) = run(By::Voice);
        assert_eq!(card.class, ActionClass::NotUndoable, "{card:?}");
        assert!(card.action.contains("needs a click or a key press"), "{card:?}");
        for text in [&card.action, &card.target] {
            assert!(!text.contains(['\n', '\u{202e}']), "{card:?}");
        }
        assert!(card.target.contains("Fortsätt All is well"), "{card:?}");
        assert!(lines.iter().all(|l| l.state == LineState::NotDone), "{lines:?}");
        let (_, lines) = run(By::Key);
        assert!(
            lines.iter().any(|l| l.approved && l.state != LineState::NotDone),
            "{lines:?}"
        );
        assert!(lines.iter().all(|l| !l.can_undo && !l.text.contains('\n')), "{lines:?}");
    }

    /// The card of one task over files in a home folder of its own, each
    /// question answered with a click. Also the folder, to look what happened.
    fn file_card(name: &str, script: &str, text: &str) -> Option<(Exact, Folder)> {
        let (data, token) = (folder(name), owner::random_hex().unwrap());
        let old = std::time::SystemTime::now() - Duration::from_secs(9999);
        for file in [
            "Documents/tax.pdf",
            "Downloads/a.pdf",
            "Downloads/b.jpg",
            "Downloads/c.jpg",
            "Downloads/song.mp3",
        ] {
            let path = data.0.join("home").join(file);
            std::fs::create_dir_all(path.parent().unwrap()).unwrap();
            std::fs::write(&path, file).unwrap();
            // A file that is still being written is left alone.
            let f = std::fs::File::options().write(true).open(&path).unwrap();
            f.set_modified(old).unwrap();
        }
        let b = start_brain_in(&data.0, Some(&token), Some(script))?;
        let tree = Rc::default();
        form(&tree);
        let (_, events) = task(&b, &token, &tree, text);
        let card = events.borrow().iter().find_map(|e| match e {
            UiEvent::Confirm { exact, .. } => exact.clone(),
            _ => None,
        });
        Some((
            card.unwrap_or_else(|| panic!("never asked: {:?}", events.borrow())),
            data,
        ))
    }

    #[test]
    fn the_card_shows_the_new_name_and_why_it_asks() {
        let _turn = TURN.lock().unwrap_or_else(|e| e.into_inner());
        let script = "clients/core/tests/undo_rename.txt";
        let Some((card, data)) = file_card("rename", script, "Put my Downloads folder in order") else {
            return;
        };
        let shown = format!("{} | {} | {}", card.action, card.target, card.content);
        for part in ["tax.pdf", "zzz.pdf", "outside the folders you named"] {
            assert!(shown.contains(part), "{part}: {card:?}");
        }
        assert!(card.target.contains("zzz.pdf"), "{card:?}");
        assert!(data.0.join("home/Documents/zzz.pdf").exists());
    }

    #[test]
    fn the_card_shows_the_whole_tidy_plan() {
        let _turn = TURN.lock().unwrap_or_else(|e| e.into_inner());
        let script = "clients/core/tests/undo_tidy.txt";
        let Some((card, data)) = file_card("tidy", script, "tidy my Downloads") else {
            return;
        };
        assert!(
            card.content.contains("Move 4 files in Downloads: 2 to Pictures"),
            "{card:?}"
        );
        assert!(data.0.join("home/Downloads/Pictures/b.jpg").exists());
    }

    #[test]
    fn the_demo_and_the_first_look_need_no_app_and_only_our_own_brain_gets_undo() {
        let _turn = TURN.lock().unwrap_or_else(|e| e.into_inner());
        let (data, token) = (folder("demo"), owner::random_hex().unwrap());
        let Some(b) = start_brain_in(&data.0, Some(&token), None) else {
            return;
        };
        let tree = Rc::default();
        form(&tree);
        let before = values(&tree);
        let (out, events) = ask(&b, &token, &tree, UndoAsk::Demo);
        assert_eq!(out, Ok(()), "{:?}", events.borrow());
        assert!(report(&events).undone > 0 && !report(&events).stopped);
        assert!(receipt(&events).lines.iter().all(|l| l.state == LineState::Undone));
        assert!(events.borrow().iter().any(|e| matches!(e, UiEvent::Say { .. })));
        assert_eq!(ask(&b, &token, &tree, UndoAsk::Recover).0, Ok(()));
        // Nothing left to undo.
        let (out, events) = ask(&b, &token, &tree, UndoAsk::Last);
        assert_eq!((out, report(&events).undone), (Ok(()), 0));
        assert_eq!(values(&tree), before);
        // A brain that does not prove the token gets nothing, not even an offer.
        assert!(ask(&b, &owner::random_hex().unwrap(), &tree, UndoAsk::Last).0.is_err());
    }
}

/// Memory in KB, processor seconds, threads and open files of a process.
#[cfg(target_os = "macos")]
fn usage(pid: u32) -> (f64, f64, usize, usize) {
    let run = |cmd: &str, args: &[&str]| {
        String::from_utf8_lossy(&Command::new(cmd).args(args).output().unwrap().stdout).into_owned()
    };
    let pid = pid.to_string();
    let ps = run("ps", &["-o", "rss=,time=", "-p", &pid]);
    let mut words = ps.split_whitespace();
    let memory = words.next().unwrap().parse().unwrap();
    let time = words.next().unwrap().replace(',', ".");
    let seconds = time
        .split(':')
        .fold(0.0, |t, part| t * 60.0 + part.parse::<f64>().unwrap());
    let threads = run("ps", &["-M", "-p", &pid]).lines().count() - 1;
    (memory, seconds, threads, run("lsof", &["-p", &pid]).lines().count())
}

/// X06: the shared Rust client and a brain that sees a new connection for each
/// task, as the Windows app makes one. Simulated: fake screen and a scripted
/// AI. `cargo test --test brain_e2e -- --ignored --nocapture a_long_run`,
/// OPENPA_LONG_TASKS and OPENPA_LONG_IDLE (seconds) set how long.
#[cfg(target_os = "macos")]
#[test]
#[ignore = "takes minutes"]
fn a_long_run_leaves_nothing_behind() {
    use openpa_client_core::runner::{parse_args, run};
    let number = |name: &str, or: u64| std::env::var(name).ok().and_then(|v| v.parse().ok()).unwrap_or(or);
    let Some(b) = brain() else { return };
    let (me, brain) = (std::process::id(), b.child.id());
    let args = [
        "--fake",
        "--brain",
        &b.url,
        "--text",
        "show me a dry run",
        "--seconds",
        "20",
    ];
    let task = parse_args(&args.map(String::from)).unwrap();
    let mut first = None;
    let tasks = number("OPENPA_LONG_TASKS", 100);
    for n in 1..=tasks {
        run("openpa-test/0.1", &task, fakes::backends(Some(APP)).0).unwrap();
        if n % 20 == 0 {
            let now = (usage(me), usage(brain));
            println!("after {n}: client {:?} brain {:?}", now.0, now.1);
            first.get_or_insert(now);
        }
    }
    let (first, last) = (first.unwrap(), (usage(me), usage(brain)));
    for (who, a, z) in [("client", first.0, last.0), ("brain", first.1, last.1)] {
        assert!(
            z.2 <= a.2 + 1 && z.3 <= a.3 + 2,
            "{who} left threads or files: {a:?} {z:?}"
        );
        assert!(z.0 - a.0 < 20_000.0, "{who} grew: {a:?} {z:?}");
    }
    // At rest with a session open, as while Open PA listens: a picture a second goes out.
    let idle = number("OPENPA_LONG_IDLE", 60);
    let t = WsTransport::connect(&b.url, Duration::from_secs(5)).unwrap();
    let mut c = Client::new(ClientConfig::new("openpa-test/0.1"), t, fakes::backends(Some(APP)).0);
    c.start(Duration::from_secs(5)).unwrap();
    let (before, start) = ((usage(me), usage(brain)), Instant::now());
    let mut last = start;
    while start.elapsed() < Duration::from_secs(idle) {
        c.pump(Duration::from_millis(100)).unwrap();
        if last.elapsed() >= Duration::from_secs(1) {
            last = Instant::now();
            c.capture_once().unwrap();
        }
    }
    assert!(!c.stopped());
    let after = (usage(me), usage(brain));
    for (who, a, z) in [("client", before.0, after.0), ("brain", before.1, after.1)] {
        let share = 100.0 * (z.1 - a.1) / idle as f64;
        println!(
            "idle {idle} s: {who} {share:.2} % of one core, memory {} -> {} KB",
            a.0, z.0
        );
        assert!(share < 1.0, "{who} is busy at rest");
    }
}
