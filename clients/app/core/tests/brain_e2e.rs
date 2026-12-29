//! The app's bridge and launcher against the real Python brain with the
//! scripted fake model (`clients/scripts/fake_brain.py`), over loopback.
//! Fake OS backends: nothing on this machine is captured or touched.
//!
//! Runs when OPENPA_PYTHON points at a Python with the brain installed
//! (`make test-clients` sets it); skipped otherwise, with a message.

use std::io::{BufRead, BufReader, Write};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use openpa_app_core::brain::{BrainManager, BrainStatus, START_WAIT};
use openpa_app_core::bridge::{Bridge, BridgeConfig, EventSink, NullSink, TaskInfo, TaskState};
use openpa_app_core::keys::{KeyStore, Secret};
use openpa_app_core::os::FakeFactory;
use openpa_app_core::overlay::OverlayModel;
use openpa_client_core::protocol::undo::By;
use openpa_client_core::ui::{CompanionState, DrawOp};

fn root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("..")
        .join("..")
        .join("..")
}

fn python() -> Option<String> {
    let p = std::env::var("OPENPA_PYTHON").ok();
    if p.is_none() {
        eprintln!("skipped: set OPENPA_PYTHON to a Python with the brain installed");
    }
    p
}

/// A free port no parallel test is given too, below the range the OS hands out
/// for port 0 (a released port 0 choice is soon someone else's). Looked at, not
/// bound: a child another test spawns at that moment could inherit the socket
/// (macOS marks it close-on-exec only after creating it) and hold the port.
fn free_port() -> u16 {
    use std::sync::atomic::{AtomicU16, Ordering};
    static NEXT: AtomicU16 = AtomicU16::new(0);
    loop {
        let port = 20_000 + (std::process::id() % 1000) as u16 * 20 + NEXT.fetch_add(1, Ordering::SeqCst) % 20;
        if std::net::TcpStream::connect(("127.0.0.1", port)).is_err() {
            return port;
        }
    }
}

struct Server {
    child: Child,
    url: String,
}

impl Drop for Server {
    fn drop(&mut self) {
        drop(self.child.stdin.take());
        let end = Instant::now() + Duration::from_secs(3);
        while Instant::now() < end {
            if let Ok(Some(_)) = self.child.try_wait() {
                return;
            }
            std::thread::sleep(Duration::from_millis(20));
        }
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

fn fake_brain(python: &str) -> Server {
    test_server(python, &[])
}

fn test_server(python: &str, extra: &[&str]) -> Server {
    test_server_in(python, extra, &root().join(".scratch/app-fake-brain"), None)
}

fn test_server_in(python: &str, extra: &[&str], data: &std::path::Path, token: Option<&str>) -> Server {
    std::fs::create_dir_all(data).unwrap();
    let mut child = Command::new(python)
        .arg(root().join("clients/scripts/fake_brain.py"))
        .args(extra)
        .arg("--data-dir")
        .arg(data)
        .env_remove("OPENPA_OWNER_TOKEN")
        .envs(token.map(|t| ("OPENPA_OWNER_TOKEN", t)))
        .current_dir(root())
        .env_remove("OPENAI_API_KEY")
        .env_remove("ANTHROPIC_API_KEY")
        .env_remove("GEMINI_API_KEY")
        .env_remove("OPENROUTER_API_KEY")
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
        .unwrap_or_else(|| panic!("fake brain said {line:?}"))
        .to_string();
    Server {
        child,
        url: format!("ws://127.0.0.1:{port}/v1/session"),
    }
}

/// A brain stand-in that answers session.create and then never finishes
/// anything, so a task stays running until it is stopped.
fn silent_brain(python: &str) -> Server {
    stub_brain(python, "")
}

/// The same, but it says what it heard.
fn hearing_brain(python: &str) -> Server {
    stub_brain(python, "open male")
}

fn stub_brain(python: &str, hears: &str) -> Server {
    let script = r#"
import asyncio, json, sys
from websockets.asyncio.server import serve
async def h(ws):
    try:
        async for m in ws:
            if isinstance(m, str) and '"session.create"' in m:
                await ws.send(json.dumps({"type": "session.created", "id": "e1", "session": "s1", "ts": 0,
                                          "data": {"session": "s1", "brain": "stub"}}))
            if isinstance(m, str) and '"input.audio.end"' in m and sys.argv[1]:
                await ws.send(json.dumps({"type": "speech.heard", "id": "e2", "session": "s1", "ts": 0,
                                          "data": {"text": sys.argv[1], "status": "run"}}))
    except Exception:
        pass
async def main():
    async with serve(h, "127.0.0.1", 0, origins=[None]) as s:
        print("PORT", s.sockets[0].getsockname()[1], flush=True)
        await asyncio.get_running_loop().run_in_executor(None, sys.stdin.read)
asyncio.run(main())
"#;
    let mut child = Command::new(python)
        .args(["-I", "-c", script, hears])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::inherit())
        .spawn()
        .expect("start the stand-in brain");
    let mut line = String::new();
    BufReader::new(child.stdout.take().unwrap())
        .read_line(&mut line)
        .unwrap();
    let port = line.trim().strip_prefix("PORT ").unwrap().to_string();
    Server {
        child,
        url: format!("ws://127.0.0.1:{port}/v1/session"),
    }
}

fn bridge(url: &str, seconds: u64) -> Bridge {
    let b = Bridge::new(
        BridgeConfig {
            brain_url: url.into(),
            seconds,
            drive_available: true,
        },
        Arc::new(FakeFactory),
        Arc::new(NullSink),
    );
    b.set_own_only(false); // a brain the user started
    b
}

fn finished(b: &Bridge, id: u64) -> TaskInfo {
    let end = Instant::now() + Duration::from_secs(40);
    loop {
        let t = b.tasks().into_iter().find(|t| t.id == id).unwrap();
        if t.state != TaskState::Running || Instant::now() > end {
            return t;
        }
        std::thread::sleep(Duration::from_millis(30));
    }
}

#[test]
fn a_dry_run_task_finishes_against_the_real_brain() {
    let Some(py) = python() else { return };
    let brain = fake_brain(&py);
    let b = bridge(&brain.url, 20);
    let id = b.ask("show me a dry run", "dry-run", None).unwrap();
    let t = finished(&b, id);
    assert_eq!(t.state, TaskState::Done, "{t:?}");
    assert!(t.lines.iter().any(|l| l.starts_with("session ")), "{:?}", t.lines);
    assert!(
        t.lines.iter().any(|l| l.starts_with("say:") && l.contains("dry run")),
        "{:?}",
        t.lines
    );
    assert!(t.lines.iter().any(|l| l.contains("ok=true")), "{:?}", t.lines);
}

#[test]
fn guide_mode_also_runs() {
    let Some(py) = python() else { return };
    let brain = fake_brain(&py);
    let b = bridge(&brain.url, 20);
    let id = b.ask("show me a dry run", "guide", None).unwrap();
    assert_eq!(finished(&b, id).state, TaskState::Done);
    let next = b.follow_up("show that again", "guide", None, id).unwrap();
    let task = finished(&b, next);
    assert_eq!(task.state, TaskState::Done, "{task:?}");
    assert!(!task.lines.iter().any(|line| line.contains("brain error")));
}

#[test]
fn stop_ends_a_running_task_as_esc_twice() {
    let Some(py) = python() else { return };
    let brain = silent_brain(&py);
    let b = bridge(&brain.url, 60);
    let id = b.ask("never finishes", "dry-run", None).unwrap();
    // Wait until the session is up (its first line), then stop.
    let end = Instant::now() + Duration::from_secs(20);
    while !b.tasks()[0].lines.iter().any(|l| l.starts_with("session ")) {
        assert!(Instant::now() < end, "session never started: {:?}", b.tasks());
        std::thread::sleep(Duration::from_millis(30));
    }
    assert_eq!(b.ask("second", "dry-run", None).unwrap_err().code, "busy");
    assert!(b.stop(id));
    let t = finished(&b, id);
    assert_eq!(t.state, TaskState::Stopped, "{t:?}");
    assert!(t.lines.iter().any(|l| l.contains("Esc pressed twice")), "{:?}", t.lines);
}

/// X02, simulated: the app's Stop button while the brain says nothing at all.
#[test]
fn fifty_stops_with_a_silent_brain_end_the_task() {
    let Some(py) = python() else { return };
    let brain = silent_brain(&py);
    let b = bridge(&brain.url, 60);
    let mut ms = Vec::new();
    for i in 0..50u64 {
        let id = b.ask("never finishes", "dry-run", None).unwrap();
        let up = Instant::now() + Duration::from_secs(20);
        while !b
            .tasks()
            .iter()
            .any(|t| t.id == id && t.lines.iter().any(|l| l.starts_with("session ")))
        {
            assert!(Instant::now() < up, "session never started");
            std::thread::sleep(Duration::from_millis(5));
        }
        std::thread::sleep(Duration::from_millis(i * 3));
        let at = Instant::now();
        assert!(b.stop(id));
        while !b
            .tasks()
            .iter()
            .any(|t| t.id == id && t.lines.iter().any(|l| l.contains("Esc pressed twice")))
        {
            assert!(at.elapsed() < Duration::from_secs(5), "try {i}: still running");
            std::thread::sleep(Duration::from_millis(1));
        }
        ms.push(at.elapsed().as_secs_f64() * 1000.0);
        assert_eq!(finished(&b, id).state, TaskState::Stopped);
    }
    ms.sort_by(f64::total_cmp);
    println!(
        "X02 windows (simulated) Stop button, silent brain: 50 tries, median {:.1} ms, worst {:.1} ms",
        ms[25], ms[49]
    );
    assert!(ms[49] < 200.0, "{ms:?}");
}

#[test]
fn the_launcher_starts_the_brain_on_loopback_and_stops_it_on_shutdown() {
    let Some(py) = python() else { return };
    // Another test's server may take the port between picking it and starting
    // the brain: pick again when something already answers.
    let keys = KeyStore::memory();
    keys.set("OPENAI_API_KEY", "<TEST_KEY_NOT_REAL>").unwrap();
    let mut m;
    let mut status;
    let mut tries = 0;
    loop {
        let port = free_port();
        m = BrainManager::new(&format!("ws://127.0.0.1:{port}/v1/session")).unwrap();
        m.set_own_only(false); // a busy port is tried again below
        // The key store is read only because a brain is started, and only as environment.
        status = m.ensure(
            Some(std::path::Path::new(&py)),
            || keys.brain_env(&openpa_app_core::ai::Ai::memory().wanted()),
            &[],
            START_WAIT,
        );
        tries += 1;
        if status != BrainStatus::Connected || tries >= 5 {
            break;
        }
    }
    assert_eq!(status, BrainStatus::Started, "{status:?}");
    assert_eq!(m.status(), BrainStatus::Started);
    m.shutdown();
    std::thread::sleep(Duration::from_millis(300));
    assert!(
        matches!(m.status(), BrainStatus::Disconnected { .. }),
        "brain stopped on quit"
    );
    let _ = std::io::stdout().flush();
}

/// The AI list against the brain this app starts: nothing is allowed without
/// the user's yes word for word, and only an allowed AI's key ever arrives.
#[test]
fn the_ai_list_gives_a_key_only_after_the_yes_and_takes_it_back() {
    use openpa_app_core::ai::{Ai, active};
    use openpa_app_core::settings::Settings;
    use openpa_client_core::settings_link::{LinkEvent, SettingsLink};
    use serde_json::json;
    use std::sync::mpsc::channel;

    let Some(py) = python() else { return };
    let data = root().join(format!(".scratch/app-ai-{}", std::process::id()));
    std::fs::create_dir_all(&data).unwrap();
    let keys = KeyStore::memory();
    keys.set("OPENAI_API_KEY", "<TEST_KEY_NOT_REAL>").unwrap();
    keys.set("GEMINI_API_KEY", "<OTHER_KEY_NOT_REAL>").unwrap();
    let ai = Ai::memory();
    let start = |ai: &Ai| {
        for _ in 0..5 {
            let mut m = BrainManager::new(&format!("ws://127.0.0.1:{}/v1/session", free_port())).unwrap();
            m.set_own_only(false); // a busy port is tried again below
            let env = || {
                let mut env = keys.brain_env(&ai.wanted())?;
                env.push(("OPENPA_DATA_DIR".into(), Secret::new(data.to_string_lossy())));
                Ok(env)
            };
            let args = Settings::default().brain_args(false);
            match m.ensure(Some(std::path::Path::new(&py)), env, &args, START_WAIT) {
                BrainStatus::Started => {
                    ai.started(Some(
                        ai.wanted().intersection(&keys.saved().unwrap()).copied().collect(),
                    ));
                    return m;
                }
                BrainStatus::Connected => {}
                other => panic!("{other:?}"),
            }
        }
        panic!("no free port");
    };
    let open = |m: &BrainManager| {
        let (tx, rx) = channel();
        let link = SettingsLink::open("test", m.url(), m.owner().unwrap().expose(), move |e| {
            let _ = tx.send(e);
        });
        (link, rx)
    };
    // Applies events until the list says so.
    let until =
        |rx: &std::sync::mpsc::Receiver<LinkEvent>, link: &SettingsLink, what: &str, ok: &dyn Fn(&Ai) -> bool| {
            let end = Instant::now() + Duration::from_secs(20);
            while !ok(&ai) {
                let left = end.saturating_duration_since(Instant::now());
                let e = rx.recv_timeout(left).unwrap_or_else(|_| panic!("never: {what}"));
                for (kind, data) in ai.apply(e, ("openai", "")).send {
                    link.send(kind, data);
                }
            }
        };
    let saved = keys.saved().unwrap();
    let row = |ai: &Ai, id: &str| {
        let list = ai.view(&saved).list?;
        list.routes.into_iter().find(|r| r.id == id)
    };

    let mut brain = start(&ai);
    let (link, rx) = open(&brain);
    // An earlier version's choice moves in: on and first, but not allowed.
    until(&rx, &link, "moved", &|ai| {
        ai.view(&saved)
            .list
            .is_some_and(|l| l.active && l.routes[0].id == "openai" && l.routes[0].enabled)
    });
    let openai = row(&ai, "openai").unwrap();
    assert!(!openai.accepted && !openai.has_key && !openai.ready);
    assert!(!ai.restart_due(&saved), "a saved key alone changes nothing");

    let (kind, yes) = ai.allow("openai", "OpenAI and friends");
    link.send(kind, yes);
    until(&rx, &link, "a yes for someone else is refused", &|ai| {
        ai.view(&saved).problem.is_some()
    });
    assert!(!row(&ai, "openai").unwrap().accepted);

    let (kind, yes) = ai.allow("openai", &openai.receiver);
    link.send(kind, yes);
    until(&rx, &link, "allowed", &|ai| {
        row(ai, "openai").is_some_and(|r| r.accepted)
    });
    assert!(ai.restart_due(&saved));
    assert!(!row(&ai, "openai").unwrap().has_key, "the running brain has no key");
    drop(link);
    brain.shutdown();

    let mut brain = start(&ai);
    let (link, rx) = open(&brain);
    until(&rx, &link, "the key arrived", &|ai| {
        row(ai, "openai").is_some_and(|r| r.has_key)
    });
    assert!(!row(&ai, "gemini").unwrap().has_key, "no key of an AI that is off");
    assert!(!row(&ai, "openai").unwrap().ready, "paid: it waits for a limit");
    let (kind, limit) = ai
        .change(json!({"id": "openai", "usd_per_day": 1.0, "usd_in": 1.0, "usd_out": 2.0}))
        .unwrap();
    link.send(kind, limit);
    until(&rx, &link, "ready", &|ai| {
        ai.view(&saved)
            .list
            .is_some_and(|l| active(&l).is_some_and(|r| r.id == "openai"))
    });

    let (kind, no) = ai.withdraw("openai");
    link.send(kind, no);
    until(&rx, &link, "taken back", &|ai| {
        row(ai, "openai").is_some_and(|r| !r.accepted)
    });
    assert!(ai.restart_due(&saved) && ai.wanted().is_empty());

    // Without the token of this start there is no list to read.
    let (tx, other) = channel();
    let _link = SettingsLink::open("test", brain.url(), &"0".repeat(64), move |e| {
        let _ = tx.send(e);
    });
    assert!(matches!(
        other.recv_timeout(Duration::from_secs(20)).unwrap(),
        LinkEvent::Closed(_)
    ));
    drop(link);
    brain.shutdown();
    let _ = std::fs::remove_dir_all(&data);
}

/// Undo from the buttons, against the real brain with a journal of its own.
#[test]
fn the_undo_buttons_run_the_demo_and_never_overlap_a_task() {
    use openpa_app_core::owner::OwnerToken;
    use openpa_app_core::receipts::{Asking, ReceiptsModel, Working};
    use openpa_client_core::protocol::undo::LineState;

    #[derive(Default)]
    struct Cards(Mutex<Vec<ReceiptsModel>>, AtomicUsize);
    impl EventSink for Cards {
        fn task_changed(&self, _: &TaskInfo) {}
        fn receipts_changed(&self, m: &ReceiptsModel) {
            self.0.lock().unwrap().push(m.clone());
        }
        fn receipt_asks(&self) {
            self.1.fetch_add(1, Ordering::SeqCst);
        }
    }

    let Some(py) = python() else { return };
    let token = OwnerToken::new().unwrap();
    let data = root().join(format!(".scratch/app-undo-{}", std::process::id()));
    let brain = test_server_in(&py, &[], &data, Some(token.expose()));
    let cards = Arc::new(Cards::default());
    let config = BridgeConfig {
        brain_url: brain.url.clone(),
        seconds: 20,
        drive_available: false,
    };
    let b = Bridge::new(config, Arc::new(FakeFactory), cards.clone());
    // Not our brain: there is no undo to offer.
    assert_eq!(b.undo("demo").unwrap_err().code, "undo_unavailable");
    b.set_owner(Some(token));
    assert!(b.receipts().available);
    // Nothing is shown, so there is nothing these could be about.
    for action in ["last", "all", "interrupted", "keep", "rm -rf"] {
        assert!(b.undo(action).is_err(), "{action}");
    }
    b.look_for_interrupted();
    assert!(!b.receipts().has_card());
    // The undo shortcut, with nothing to undo: it says so, on the card.
    b.press_undo_shortcut();
    wait_for("the answer to the shortcut", || cards.1.load(Ordering::SeqCst) == 1);
    let m = b.receipts();
    assert_eq!(m.problem.unwrap().detail.as_deref(), Some("There is nothing to undo."));
    assert!(m.visible && b.undo("asked").is_err());

    b.undo("demo").unwrap();
    assert_eq!(b.receipts().working, Some(Working::Demo));
    assert_eq!(b.ask("something else", "dry-run", None).unwrap_err().code, "busy");
    assert_eq!(b.undo("demo").unwrap_err().code, "busy");
    wait_for("the end of the demo", || b.receipts().working.is_none());
    wait_for("the demo's receipt", || b.receipts().receipt.is_some());
    let m = b.receipts();
    assert!(m.problem.is_none() && m.visible, "{m:?}");
    // The first page shows these sentences; the same on the Mac.
    let said = m.said.iter().map(|s| s.text.as_str()).collect::<Vec<_>>().join("\n");
    assert!(
        said.contains("Made 7 folders and moved 12 files, 19 changes in all."),
        "{said}"
    );
    assert_eq!(m.report.unwrap().undone, 19);
    assert!(m.receipt.unwrap().lines.iter().all(|l| l.state == LineState::Undone));
    assert!(cards.0.lock().unwrap().iter().any(|m| m.working == Some(Working::Demo)));
    b.show_receipt(false);
    assert!(!b.receipts().visible);
    wait_for("the end of its session", || b.hold());
    b.release();
    // Held down or pressed again and again: one look, and never an undo.
    let asks = cards.1.load(Ordering::SeqCst);
    for _ in 0..10 {
        b.press_undo_shortcut();
    }
    assert_eq!(b.receipts().asking, Some(Asking::Waiting));
    wait_for("the answer", || b.receipts().visible);
    wait_for("the keyboard", || cards.1.load(Ordering::SeqCst) == asks + 1);
    let m = b.receipts();
    assert_eq!(m.problem.unwrap().detail.as_deref(), Some("There is nothing to undo."));
    assert!(m.asking.is_none() && b.undo("asked").is_err());

    // A brain that went away: said, not guessed.
    drop(brain);
    wait_for("the undo session to end", || b.undo("demo").is_ok());
    wait_for("the end of the second demo", || b.receipts().working.is_none());
    assert_eq!(b.receipts().problem.unwrap().code, "unavailable");
    let _ = std::fs::remove_dir_all(&data);
}

/// A brain stand-in that plays one task: label, drawings, a confirmation, and
/// its outcome depends on the user's answer.
fn scripted_brain(python: &str) -> Server {
    let script = include_str!("../../scripts/scripted_brain.py");

    let mut child = Command::new(python)
        .args(["-I", "-c", script])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::inherit())
        .spawn()
        .expect("start the scripted brain");
    let mut line = String::new();
    BufReader::new(child.stdout.take().unwrap())
        .read_line(&mut line)
        .unwrap();
    let port = line.trim().strip_prefix("PORT ").unwrap().to_string();
    Server {
        child,
        url: format!("ws://127.0.0.1:{port}/v1/session"),
    }
}

#[derive(Default)]
struct Rec(Mutex<Vec<OverlayModel>>);
impl EventSink for Rec {
    fn task_changed(&self, _: &TaskInfo) {}
    fn overlay_changed(&self, m: &OverlayModel) {
        self.0.lock().unwrap().push(m.clone());
    }
}

fn overlay_bridge(url: &str) -> (Bridge, Arc<Rec>) {
    let rec = Arc::new(Rec::default());
    let b = Bridge::new(
        BridgeConfig {
            brain_url: url.into(),
            seconds: 30,
            drive_available: true,
        },
        Arc::new(FakeFactory),
        rec.clone(),
    );
    b.set_own_only(false); // a brain the user started
    (b, rec)
}

fn wait_for(what: &str, mut f: impl FnMut() -> bool) {
    let end = Instant::now() + Duration::from_secs(20);
    while !f() {
        assert!(Instant::now() < end, "timed out waiting for {what}");
        std::thread::sleep(Duration::from_millis(30));
    }
}

#[test]
fn the_overlay_shows_states_drawings_and_a_confirmation_the_user_approves() {
    let Some(py) = python() else { return };
    let brain = scripted_brain(&py);
    let (b, rec) = overlay_bridge(&brain.url);
    let id = b.ask("draw and send", "dry-run", None).unwrap();
    wait_for("the confirm pill", || b.overlay().confirm.is_some());
    let m = b.overlay();
    assert_eq!(m.state, CompanionState::Working);
    assert_eq!(m.confirm.as_ref().unwrap().summary, "press return (send)");
    assert!(
        matches!(&m.drawings[0].op, DrawOp::Circle { x, y, r, label } if (*x, *y, *r) == (100.5, 200.5, 30.0) && label.as_deref() == Some("here"))
    );
    assert!(matches!(m.drawings[1].op, DrawOp::Arrow { .. }));
    b.answer_confirm("k1", true, By::Click); // "Now"
    let t = finished(&b, id);
    assert_eq!(t.state, TaskState::Done, "{t:?}");
    let end = b.overlay();
    assert_eq!(end.state, CompanionState::Done);
    assert_eq!(end.say.as_deref(), Some("approved"));
    assert!(end.confirm.is_none());
    assert_eq!(end.drawings.len(), 2, "Done keeps the drawings");
    let states: Vec<CompanionState> = rec.0.lock().unwrap().iter().map(|m| m.state).collect();
    assert!(states.contains(&CompanionState::Thinking) && states.contains(&CompanionState::Working));
}

#[test]
fn cancel_denies_and_the_brain_hears_it() {
    let Some(py) = python() else { return };
    let brain = scripted_brain(&py);
    let (b, _) = overlay_bridge(&brain.url);
    let id = b.ask("send it", "guide", None).unwrap();
    wait_for("the confirm pill", || b.overlay().confirm.is_some());
    b.answer_confirm("k1", false, By::Key);
    assert_eq!(finished(&b, id).state, TaskState::Done);
    assert_eq!(b.overlay().say.as_deref(), Some("denied"));
}

#[test]
fn stop_while_the_pill_is_open_denies_it_and_clears_the_overlay() {
    let Some(py) = python() else { return };
    let brain = scripted_brain(&py);
    let (b, _) = overlay_bridge(&brain.url);
    let id = b.ask("send it", "dry-run", None).unwrap();
    wait_for("the confirm pill", || b.overlay().confirm.is_some());
    assert!(b.stop(id));
    let t = finished(&b, id);
    assert_eq!(t.state, TaskState::Stopped, "{t:?}");
    let m = b.overlay();
    assert_eq!(m.state, CompanionState::Paused);
    assert!(m.confirm.is_none() && m.drawings.is_empty());
}

#[test]
fn a_private_task_binds_the_picked_app() {
    let Some(py) = python() else { return };
    let brain = fake_brain(&py);
    let (b, _) = overlay_bridge(&brain.url);
    assert_eq!(b.list_apps().unwrap()[0].name, "FixtureApp");
    // The scripted Demo model runs in dry-run only: the brain refuses it in Private mode.
    let id = b.ask("show me a dry run", "background", Some("FixtureApp")).unwrap();
    let t = finished(&b, id);
    assert_eq!(t.state, TaskState::Failed, "{t:?}");
    assert!(t.error.unwrap().contains("dry-run only"));
    let id = b.ask("show me a dry run", "dry-run", Some("FixtureApp")).unwrap();
    let t = finished(&b, id);
    assert_eq!(t.app.as_deref(), Some("FixtureApp"));
    assert_eq!(t.state, TaskState::Done, "{t:?}");
}

fn loud(secs: f64) -> Vec<i16> {
    (0..(24_000.0 * secs) as usize)
        .map(|i| ((i as f64 * 2.0 * std::f64::consts::PI * 300.0 / 24_000.0).sin() * 12_000.0) as i16)
        .collect()
}

#[test]
fn push_to_talk_reaches_the_real_brain_and_starts_the_spoken_task() {
    use openpa_app_core::mic::FakeMic;
    use openpa_app_core::voice::Ptt;
    let Some(py) = python() else { return };
    let brain = fake_brain(&py); // stt = fake:search: a scripted transcript
    let b = bridge(&brain.url, 30);
    let mic = FakeMic::default();
    let ptt = Ptt::new(b.clone(), Box::new(mic.clone()));
    ptt.press("dry-run", None).unwrap();
    assert!(mic.running_now(), "the microphone opens on the key");
    // The session has to be up before the brain takes audio; the bridge queues until then.
    for piece in said(1.0).chunks(960) {
        mic.feed(piece);
        std::thread::sleep(Duration::from_millis(5));
    }
    ptt.release();
    assert!(!mic.running_now(), "and closes on release");
    let id = b.tasks()[0].id;
    let t = finished(&b, id);
    assert_eq!(t.state, TaskState::Done, "{t:?}");
    assert!(
        !t.text.is_empty(),
        "the spoken request is named after it is heard: {t:?}"
    );
    assert!(t.lines.iter().any(|l| l.starts_with("say:")), "{:?}", t.lines);
}

/// What was said, then the short quiet before the key comes up.
fn said(secs: f64) -> Vec<i16> {
    let mut pcm = loud(secs);
    pcm.extend(vec![0i16; 7200]);
    pcm
}

/// One push to talk of `pcm` in a dry run against a brain that hears `words`.
fn spoken(py: &str, words: &str, pcm: &[i16], unplug: bool) -> (Server, Bridge, u64) {
    use openpa_app_core::mic::FakeMic;
    use openpa_app_core::voice::Ptt;
    let brain = test_server(py, &["--heard", words]);
    let b = bridge(&brain.url, 30);
    let mic = FakeMic::default();
    let ptt = Ptt::new(b.clone(), Box::new(mic.clone()));
    ptt.press("dry-run", None).unwrap();
    for piece in pcm.chunks(960) {
        mic.feed(piece);
    }
    if unplug {
        mic.unplug();
    }
    ptt.release();
    let id = b.tasks()[0].id;
    (brain, b, id)
}

#[test]
fn words_that_are_cut_short_or_unsure_wait_for_the_user() {
    use openpa_client_core::protocol::HeardStatus::{Cut, Run, Unsure};
    let Some(py) = python() else { return };
    let whole = said(1.5);
    for (words, pcm, unplug, want) in [
        ("read the settings aloud", &whole, false, Run),
        ("send an email to", &whole, false, Cut),
        ("I'll do that", &whole, false, Unsure),
        ("read the settings aloud", &loud(1.5), false, Cut), // the key came up in the middle of a sound
        ("read the settings aloud", &whole, true, Cut),      // the microphone went away
    ] {
        let (_brain, b, id) = spoken(&py, words, pcm, unplug);
        let t = finished(&b, id);
        let heard = t.heard.clone().unwrap_or_else(|| panic!("{words}: {t:?}"));
        assert_eq!(heard.status, want, "{words}: {t:?}");
        assert_eq!(t.text, heard.text);
        assert_eq!(t.waits_for_words(), want != Run);
        // Words that only sound like an undo come with what it was taken for.
        let own = (want == Unsure).then_some(words);
        assert_eq!(
            (heard.heard.as_deref(), heard.text != words),
            (own, own.is_some()),
            "{t:?}"
        );
        if want == Run {
            assert_eq!(t.state, TaskState::Done, "{t:?}");
            continue;
        }
        // Nothing ran: no line, no answer, and it is not called a failure.
        assert_eq!((t.state, t.error.as_deref()), (TaskState::Stopped, None), "{t:?}");
        assert!(
            !t.lines.iter().any(|l| l.contains("ok=") || l.starts_with("say:")),
            "{t:?}"
        );
        // Return runs the words the user fixed or left as they are.
        let next = b.correct_heard("read the settings aloud", "dry-run", None, id).unwrap();
        let t = finished(&b, next);
        assert_eq!(
            (t.state, t.text.as_str()),
            (TaskState::Done, "read the settings aloud"),
            "{t:?}"
        );
        assert_eq!(
            b.correct_heard("again", "dry-run", None, id).unwrap_err().code,
            "follow_up"
        );
    }
}

/// OPA-win-19: words that only sound like an undo ask beside the pointer. No
/// key, no draft and no receipt is touched, and the question goes by itself.
#[test]
fn a_sound_alike_asks_quietly_and_goes_away() {
    use openpa_app_core::overlay::QUESTION_STAYS;
    let Some(py) = python() else { return };
    let (_brain, b, id) = spoken(&py, "I'll do that", &said(1.5), false);
    let t = finished(&b, id);
    assert!(t.asks_quietly() && t.waits_for_words(), "{t:?}");
    let o = b.overlay();
    let q = o.question.clone().expect("a question");
    assert_eq!((q.text.as_str(), q.keys, q.at), ("undo that", None, None));
    assert_eq!((o.state, o.confirm), (CompanionState::Idle, None));
    assert!(b.receipts().working.is_none() && b.receipts().asking.is_none());
    std::thread::sleep(QUESTION_STAYS + Duration::from_millis(500));
    assert_eq!(b.overlay().question, None);
    // The words can still be fixed afterwards, by typing them.
    let next = b.correct_heard("read the settings aloud", "dry-run", None, id).unwrap();
    assert_eq!(finished(&b, next).state, TaskState::Done);

    // The undo shortcut is an answer too: the question goes at once.
    b.set_undo_keys(Some("ctrl+alt+shift+Backspace".into()));
    let (_brain, b, id) = spoken(&py, "I'll do that", &said(1.5), false);
    finished(&b, id);
    assert!(b.overlay().question.is_some());
    b.press_undo_shortcut();
    assert_eq!(b.overlay().question, None);
    // A new task leaves none behind.
    let (_brain, b, id) = spoken(&py, "I'll do that", &said(1.5), false);
    finished(&b, id);
    let next = b.correct_heard("read the settings aloud", "dry-run", None, id).unwrap();
    assert_eq!(b.overlay().question, None);
    finished(&b, next);
}

#[test]
fn a_correction_stops_what_the_wrong_words_started() {
    let Some(py) = python() else { return };
    let brain = silent_brain(&py);
    let b = bridge(&brain.url, 30);
    // A typed request has no heard words to correct.
    let id = b.ask("first", "guide", None).unwrap();
    assert_eq!(
        b.correct_heard("second", "guide", None, id).unwrap_err().code,
        "follow_up"
    );
    assert_eq!(b.tasks()[0].state, TaskState::Running);
    b.stop(id);
    finished(&b, id);

    let brain = hearing_brain(&py);
    b.set_brain_url(&brain.url);
    let id = b.voice_begin("guide", None).unwrap();
    b.voice_chunk(vec![1, 0]);
    b.voice_end(false);
    let deadline = Instant::now() + Duration::from_secs(10);
    while b.tasks().last().unwrap().heard.is_none() {
        assert!(Instant::now() < deadline, "{:?}", b.tasks());
        std::thread::sleep(Duration::from_millis(20));
    }
    assert_eq!(b.tasks().last().unwrap().state, TaskState::Running);
    assert_eq!(b.correct_heard("  ", "guide", None, id).unwrap_err().code, "empty");
    let next = b.correct_heard("open mail", "guide", None, id).unwrap();
    let tasks = b.tasks();
    assert_eq!(tasks[tasks.len() - 2].state, TaskState::Stopped);
    assert!(b.stop(next));
    finished(&b, next);
}

#[test]
fn live_voice_starts_two_tasks_on_pauses_and_stops_when_dismissed() {
    use openpa_app_core::mic::FakeMic;
    use openpa_app_core::voice::Ptt;
    let Some(py) = python() else { return };
    let brain = fake_brain(&py);
    let b = bridge(&brain.url, 30);
    let mic = FakeMic::default();
    let ptt = Ptt::new(b.clone(), Box::new(mic.clone()));
    ptt.begin("dry-run", Some("FixtureApp"), None, true).unwrap();
    for turn in 1..=2 {
        for chunk in loud(0.8).chunks_exact(960) {
            mic.feed(chunk);
        }
        mic.feed(&[0; 960 * 16]);
        let deadline = Instant::now() + Duration::from_secs(8);
        while b.tasks().len() < turn {
            assert!(Instant::now() < deadline, "{:?}", b.tasks());
            std::thread::sleep(Duration::from_millis(20));
        }
        let t = finished(&b, b.tasks()[turn - 1].id);
        assert_eq!(t.state, TaskState::Done, "{t:?}");
        assert_eq!(t.app.as_deref(), Some("FixtureApp"));
        assert!(mic.running_now());
    }
    ptt.cancel();
    assert!(!mic.running_now());
    assert_eq!((mic.opened(), mic.closed()), (1, 1));
    assert_eq!(b.tasks().len(), 2);
}

#[test]
#[ignore = "needs a local Whisper server listening on 127.0.0.1:8178"]
fn live_voice_transcribes_a_request_and_spoken_stop_with_local_whisper() {
    use openpa_app_core::mic::FakeMic;
    use openpa_app_core::voice::Ptt;
    let py = python().expect("OPENPA_PYTHON");
    let brain = test_server(&py, &["--local-whisper"]);
    let b = bridge(&brain.url, 30);
    let mic = FakeMic::default();
    let ptt = Ptt::new(b.clone(), Box::new(mic.clone()));
    ptt.begin("dry-run", None, None, true).unwrap();
    for (index, name) in ["en_open_type", "en_stop"].iter().enumerate() {
        let waveform = Command::new(&py)
            .args(["-I", "-c", "import sys; from pathlib import Path; from openpa.audio import read_wav; from openpa.audio.sources import resample; sys.stdout.buffer.write(resample(*read_wav(Path(sys.argv[1])),24000))"])
            .arg(root().join(format!("tests/fixtures/voice/{name}.wav")))
            .output().unwrap();
        assert!(
            waveform.status.success(),
            "{}",
            String::from_utf8_lossy(&waveform.stderr)
        );
        let samples: Vec<i16> = waveform
            .stdout
            .chunks_exact(2)
            .map(|x| i16::from_le_bytes([x[0], x[1]]))
            .collect();
        for chunk in samples.chunks(960) {
            mic.feed(chunk);
            std::thread::sleep(Duration::from_millis(40));
        }
        let start = Instant::now();
        for _ in 0..17 {
            mic.feed(&[0; 960]);
            std::thread::sleep(Duration::from_millis(40));
        }
        while b.tasks().len() <= index {
            assert!(start.elapsed() < Duration::from_secs(10));
            std::thread::sleep(Duration::from_millis(20));
        }
        let result = finished(&b, b.tasks()[index].id);
        eprintln!(
            "{name} after last sample: {:?}, {:?}, {}",
            start.elapsed(),
            result.state,
            result.text
        );
        if index == 0 {
            assert_eq!(result.state, TaskState::Done, "{result:?}");
            assert!(result.text.to_lowercase().contains("hello"));
        } else {
            assert_eq!(result.state, TaskState::Stopped, "{result:?}");
        }
    }
    ptt.cancel();
}

#[test]
fn redirect_waits_for_the_old_session_and_rejects_a_stale_parent() {
    let Some(py) = python() else { return };
    let brain = silent_brain(&py);
    let b = bridge(&brain.url, 30);
    let id = b.ask("first", "guide", None).unwrap();
    let deadline = Instant::now() + Duration::from_secs(10);
    while b.tasks()[0].lines.is_empty() {
        assert!(Instant::now() < deadline);
        std::thread::sleep(Duration::from_millis(20));
    }
    assert!(b.follow_up("wrong scope", "guide", Some("Editor"), id).is_err());
    assert_eq!(b.tasks()[0].state, TaskState::Running);
    let next = b.follow_up("actually use blue", "guide", None, id).unwrap();
    assert_eq!(b.tasks()[0].state, TaskState::Stopped);
    assert!(b.follow_up("wrong id", "guide", None, id).is_err());
    assert!(b.stop(next));
    assert_eq!(finished(&b, next).state, TaskState::Stopped);
}

#[test]
fn silence_is_not_transcribed_and_the_voice_task_ends_with_the_reason() {
    use openpa_app_core::mic::FakeMic;
    use openpa_app_core::voice::Ptt;
    let Some(py) = python() else { return };
    let brain = fake_brain(&py);
    let b = bridge(&brain.url, 30);
    let mic = FakeMic::default();
    let ptt = Ptt::new(b.clone(), Box::new(mic.clone()));
    ptt.press("guide", None).unwrap();
    for piece in vec![0i16; 24_000].chunks(960) {
        mic.feed(piece);
    }
    ptt.release();
    let t = finished(&b, b.tasks()[0].id);
    assert_eq!(t.state, TaskState::Failed, "{t:?}");
    assert!(t.error.unwrap().contains("No speech heard"));
}

#[test]
fn the_brains_own_tools_answer_for_speech_models_and_notes() {
    use openpa_app_core::brain_cli::{BrainCli, NotesAction, SpeechRuntime};
    let Some(py) = python() else { return };
    let cli = BrainCli::new(std::path::Path::new(&py));
    let st = cli.speech_status().unwrap();
    // The runtime may or may not be installed here; the model list is the brain's four.
    assert!(matches!(
        st.runtime,
        SpeechRuntime::Ready | SpeechRuntime::NeedsRuntime | SpeechRuntime::Unavailable
    ));
    if st.runtime != SpeechRuntime::Unavailable {
        assert_eq!(st.models.len(), 4, "{st:?}");
    }
    // Read-only: listing never writes. (Add and remove touch the user's real notes file.)
    let notes = cli.notes(NotesAction::List).unwrap();
    assert!(notes.ok, "{notes:?}");
}

mod drive {
    use super::*;
    use openpa_app_core::os::{BackendFactory, Prepared};
    use openpa_app_core::owner::OwnerToken;
    use openpa_client_core::backend::Input;
    use openpa_client_core::plan::PlannedEvent;
    use openpa_client_core::privacy::TargetBinding;
    use openpa_client_core::protocol::Mode;
    use std::io::{BufRead, BufReader};
    use std::process::{Command, Stdio};
    use std::sync::atomic::{AtomicUsize, Ordering};

    /// The fake backends with an input that counts what it was asked to post.
    struct Counting {
        posts: Arc<AtomicUsize>,
    }

    struct CountInput {
        inner: Box<dyn Input>,
        posts: Arc<AtomicUsize>,
    }

    impl Input for CountInput {
        fn name(&self) -> &'static str {
            self.inner.name()
        }
        fn post(
            &mut self,
            events: &[PlannedEvent],
            mode: Mode,
            target: Option<TargetBinding>,
        ) -> Result<&'static str, String> {
            self.posts.fetch_add(events.len(), Ordering::SeqCst);
            self.inner.post(events, mode, target)
        }
        fn held(&self) -> Vec<String> {
            self.inner.held()
        }
        fn release_all(&mut self) -> Result<Vec<String>, String> {
            self.inner.release_all()
        }
    }

    impl BackendFactory for Counting {
        fn client_name(&self) -> String {
            FakeFactory.client_name()
        }
        fn label(&self) -> &'static str {
            "fake"
        }
        fn build(&self, mode: Mode, private: Option<&str>) -> Result<Prepared, String> {
            let mut p = FakeFactory.build(mode, private)?;
            let posts = self.posts.clone();
            let inner = std::mem::replace(
                &mut p.backends.input,
                Box::new(openpa_client_core::fakes::FakeInput::default()),
            );
            p.backends.input = Box::new(CountInput { inner, posts });
            Ok(p)
        }
        fn list_apps(&self) -> Result<Vec<openpa_app_core::os::AppEntry>, String> {
            Ok(vec![])
        }
    }

    /// The real brain, started the way the app starts it (owner token in its
    /// environment), with the scripted Demo model.
    fn owned_brain(py: &str) -> (BrainManager, String) {
        let mut tries = 0;
        loop {
            let port = super::free_port();
            let url = format!("ws://127.0.0.1:{port}/v1/session");
            let mut m = BrainManager::new(&url).unwrap();
            m.set_own_only(false); // a busy port is tried again below
            let extra = ["--provider".to_string(), "fake:demo".to_string()];
            // Its own data folder: a test must not write in the user's undo journal.
            let data = super::root().join(".scratch/app-owned-brain").display().to_string();
            let env = || Ok(vec![("OPENPA_DATA_DIR".to_string(), Secret::new(data))]);
            let status = m.ensure(Some(std::path::Path::new(py)), env, &extra, START_WAIT);
            tries += 1;
            if status == BrainStatus::Started {
                return (m, url);
            }
            assert!(tries < 5 && status == BrainStatus::Connected, "{status:?}");
        }
    }

    fn run(consent: bool, mode: &str, with_owner: bool) -> (Result<u64, String>, usize, Option<TaskInfo>) {
        let py = python().unwrap();
        let (m, url) = owned_brain(&py);
        let posts = Arc::new(AtomicUsize::new(0));
        let b = Bridge::new(
            BridgeConfig {
                brain_url: url,
                seconds: 30,
                drive_available: true,
            },
            Arc::new(Counting { posts: posts.clone() }),
            Arc::new(NullSink),
        );
        b.set_drive_consent(consent);
        b.set_own_only(with_owner);
        if with_owner {
            b.set_owner(m.owner());
        }
        let out = match b.ask("show me a dry run", mode, None) {
            Err(e) => (Err(e.code.to_string()), 0, None),
            Ok(id) => {
                let t = finished(&b, id);
                (Ok(id), posts.load(Ordering::SeqCst), Some(t))
            }
        };
        drop(m);
        out
    }

    #[test]
    fn without_consent_drive_is_refused_and_nothing_is_posted() {
        if python().is_none() {
            return;
        }
        let (r, posts, _) = run(false, "drive", true);
        assert_eq!(r.unwrap_err(), "drive_gated");
        assert_eq!(posts, 0);
    }

    #[test]
    fn consent_without_the_brain_the_app_started_is_not_enough() {
        if python().is_none() {
            return;
        }
        let (r, posts, _) = run(true, "drive", false);
        assert_eq!(r.unwrap_err(), "drive_owner");
        assert_eq!(posts, 0);
    }

    /// The stand-in brain that verifies the owner proof with the brain's own HMAC.
    fn owner_stand_in(py: &str, token: &OwnerToken) -> super::Server {
        let mut child = Command::new(py)
            .args([
                "-I",
                std::concat!(env!("CARGO_MANIFEST_DIR"), "/../scripts/owner_brain.py"),
            ])
            .env("OPENPA_OWNER_TOKEN", token.expose())
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::inherit())
            .spawn()
            .expect("start the owner stand-in");
        let mut line = String::new();
        BufReader::new(child.stdout.take().unwrap())
            .read_line(&mut line)
            .unwrap();
        let port = line
            .trim()
            .strip_prefix("PORT ")
            .unwrap_or_else(|| panic!("said {line:?}"))
            .to_string();
        super::Server {
            child,
            url: format!("ws://127.0.0.1:{port}/v1/session"),
        }
    }

    fn drive_run(consent: bool) -> (usize, TaskInfo) {
        let py = python().unwrap();
        let token = OwnerToken::new().unwrap();
        let brain = owner_stand_in(&py, &token);
        let posts = Arc::new(AtomicUsize::new(0));
        let b = Bridge::new(
            BridgeConfig {
                brain_url: brain.url.clone(),
                seconds: 30,
                drive_available: true,
            },
            Arc::new(Counting { posts: posts.clone() }),
            Arc::new(NullSink),
        );
        b.set_owner(Some(token));
        b.set_drive_consent(consent);
        let mode = if consent { "drive" } else { "dry-run" };
        let id = b.ask("click", mode, None).unwrap();
        let t = finished(&b, id);
        (posts.load(Ordering::SeqCst), t)
    }

    #[test]
    fn with_consent_and_the_owner_proof_drive_posts_real_input_through_the_backend() {
        if python().is_none() {
            return;
        }
        let (posts, t) = drive_run(true);
        assert_eq!(t.state, TaskState::Done, "{t:?}");
        assert!(
            posts >= 2,
            "a click and a key went through the input backend: {posts} {t:?}"
        );
    }

    #[test]
    fn the_same_task_without_drive_posts_nothing() {
        if python().is_none() {
            return;
        }
        let (posts, t) = drive_run(false);
        assert_eq!(t.state, TaskState::Done, "{t:?}");
        assert_eq!(posts, 0);
    }

    #[test]
    fn dry_run_still_posts_nothing_even_with_consent() {
        if python().is_none() {
            return;
        }
        let (_, posts, t) = run(true, "dry-run", true);
        let t = t.unwrap();
        assert_eq!(t.state, TaskState::Done, "{t:?}");
        assert_eq!(posts, 0);
    }

    #[test]
    fn a_brain_the_app_started_serves_only_the_app() {
        let Some(py) = python() else { return };
        let (m, url) = owned_brain(&py);
        // A session with no proof (another local program) gets no session at all.
        let b = bridge(&url, 10);
        let id = b.ask("show me a dry run", "dry-run", None).unwrap();
        let t = finished(&b, id);
        assert_eq!(t.state, TaskState::Failed, "{t:?}");
        let why = t.error.unwrap();
        assert!(why.contains("serves only the Open PA that started it"), "{why}");
        drop(m);
    }
}
