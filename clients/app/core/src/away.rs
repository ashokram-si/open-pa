//! Tells the user through Windows that a task ended or waits for them, only
//! while they are away. Off until they turn it on. It never says what the
//! task is, names no file and nobody, and has no buttons: an answer is given
//! in Open PA. The same rules as `AwayNotice.swift`.

use std::sync::{Arc, Mutex};
use std::time::Duration;

use crate::bridge::{TaskInfo, TaskState};
use crate::i18n::{Lang, t};
use crate::settings::SettingsStore;

/// How long the keyboard and mouse must be still.
pub const IDLE: Duration = Duration::from_secs(30);

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Event {
    Ended,
    NeedsAnswer,
}

/// The system's notifications, or a stand-in.
pub trait Desktop: Send + Sync {
    /// The user has told the system to show none from this app.
    fn refused(&self) -> bool;
    /// Since the keyboard or mouse was used. The longest there is while the
    /// screen is locked; None when the system does not say.
    fn idle(&self) -> Option<Duration>;
    /// Shows one, in the place of the one before.
    fn post(&self, text: &str);
    fn clear(&self);
}

/// Says nothing and allows nothing (`--fake`, and systems other than Windows).
pub struct Silent;
impl Desktop for Silent {
    fn refused(&self) -> bool {
        true
    }
    fn idle(&self) -> Option<Duration> {
        None
    }
    fn post(&self, _: &str) {}
    fn clear(&self) {}
}

type Later = Box<dyn Fn(Duration, Box<dyn FnOnce() + Send>) + Send + Sync>;

#[derive(Default)]
struct Now {
    /// Counts what happened, so an older second look says nothing.
    turn: u64,
    shown: bool,
    /// The task and state told last: a task reports itself on every line.
    last: Option<(u64, TaskState)>,
    /// The open confirmation.
    asks: bool,
}

pub struct AwayNotice {
    desktop: Box<dyn Desktop>,
    settings: SettingsStore,
    /// What the page found the system's language to be.
    system: Mutex<Lang>,
    later: Later,
    now: Mutex<Now>,
}

impl AwayNotice {
    pub fn new(desktop: Box<dyn Desktop>, settings: SettingsStore, lang: Lang) -> Arc<Self> {
        let later: Later = Box::new(|wait, run| {
            std::thread::spawn(move || {
                std::thread::sleep(wait);
                run();
            });
        });
        Self::with(desktop, settings, lang, later)
    }

    fn with(desktop: Box<dyn Desktop>, settings: SettingsStore, lang: Lang, later: Later) -> Arc<Self> {
        Arc::new(AwayNotice {
            desktop,
            settings,
            system: Mutex::new(lang),
            later,
            now: Mutex::default(),
        })
    }

    /// The language picked in Settings, else the system's.
    pub fn language(&self) -> Lang {
        Lang::from_code(&self.settings.get().language).unwrap_or_else(|| *self.system.lock().unwrap())
    }

    pub fn set_system_language(&self, lang: Lang) {
        *self.system.lock().unwrap() = lang;
    }

    pub fn refused(&self) -> bool {
        self.desktop.refused()
    }

    pub fn task(self: &Arc<Self>, task: &TaskInfo) {
        {
            let mut now = self.now.lock().unwrap();
            if now.last == Some((task.id, task.state)) {
                return;
            }
            now.last = Some((task.id, task.state));
        }
        match task.state {
            TaskState::Running => self.clear(),
            _ if task.asks_quietly() => {}
            _ if task.paused || task.waits_for_words() => self.tell(Event::NeedsAnswer),
            _ => self.tell(Event::Ended),
        }
    }

    /// A confirmation opened or closed.
    pub fn asks(self: &Arc<Self>, open: bool) {
        if std::mem::replace(&mut self.now.lock().unwrap().asks, open) == open {
            return;
        }
        if open {
            self.tell(Event::NeedsAnswer)
        } else {
            self.clear()
        }
    }

    fn tell(self: &Arc<Self>, e: Event) {
        if !self.settings.get().away_notices {
            return;
        }
        let mine = {
            let mut now = self.now.lock().unwrap();
            now.turn += 1;
            now.turn
        };
        let Some(idle) = self.desktop.idle() else { return };
        if idle >= IDLE {
            return self.show(mine, e);
        }
        // They may have left just now, or it was Open PA's own typing: look
        // once more when 30 s have passed.
        let this = Arc::downgrade(self);
        (self.later)(
            IDLE - idle + Duration::from_millis(500),
            Box::new(move || {
                if let Some(this) = this.upgrade()
                    && this.desktop.idle().is_some_and(|d| d >= IDLE)
                {
                    this.show(mine, e);
                }
            }),
        );
    }

    fn show(&self, turn: u64, e: Event) {
        let s = self.settings.get();
        let lang = self.language();
        let mut now = self.now.lock().unwrap();
        if now.turn != turn || !s.away_notices {
            return;
        }
        now.shown = true;
        self.desktop.post(&t(
            lang,
            match e {
                Event::Ended => "away.ended",
                Event::NeedsAnswer => "away.waits",
            },
        ));
    }

    /// The user is back, or what it was about is over.
    pub fn clear(&self) {
        let mut now = self.now.lock().unwrap();
        now.turn += 1;
        if std::mem::take(&mut now.shown) {
            self.desktop.clear();
        }
    }
}

#[cfg(windows)]
pub struct Windows;
#[cfg(windows)]
impl Desktop for Windows {
    fn refused(&self) -> bool {
        openpa_windows::win::notice::refused()
    }
    fn idle(&self) -> Option<Duration> {
        openpa_windows::win::notice::idle()
    }
    fn post(&self, text: &str) {
        if let Err(e) = openpa_windows::win::notice::post(text) {
            eprintln!("notification: {e}");
        }
    }
    fn clear(&self) {
        openpa_windows::win::notice::clear();
    }
}

pub fn system() -> Box<dyn Desktop> {
    #[cfg(windows)]
    return Box::new(Windows);
    #[cfg(not(windows))]
    Box::new(Silent)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[derive(Default)]
    struct Seen {
        idle: Option<Duration>,
        log: Vec<String>,
        waiting: Vec<(Duration, Box<dyn FnOnce() + Send>)>,
    }
    struct Fake(Arc<Mutex<Seen>>);
    impl Desktop for Fake {
        fn refused(&self) -> bool {
            false
        }
        fn idle(&self) -> Option<Duration> {
            self.0.lock().unwrap().idle
        }
        fn post(&self, text: &str) {
            self.0.lock().unwrap().log.push(text.into());
        }
        fn clear(&self) {
            self.0.lock().unwrap().log.push("cleared".into());
        }
    }

    fn start(idle: u64) -> (Arc<AwayNotice>, Arc<Mutex<Seen>>, SettingsStore) {
        let seen = Arc::new(Mutex::new(Seen::default()));
        seen.lock().unwrap().idle = Some(Duration::from_secs(idle));
        let settings = SettingsStore::memory();
        settings.update(|s| s.away_notices = true).unwrap();
        let q = seen.clone();
        let later: Later = Box::new(move |d, run| q.lock().unwrap().waiting.push((d, run)));
        let a = AwayNotice::with(Box::new(Fake(seen.clone())), settings.clone(), Lang::En, later);
        (a, seen, settings)
    }

    fn task(id: u64, state: TaskState) -> TaskInfo {
        TaskInfo {
            id,
            text: "Email Sam about the merger".into(),
            mode: "background",
            app: None,
            state,
            lines: vec!["typed the merger".into()],
            error: None,
            heard: None,
            notice: None,
            paused: false,
        }
    }

    fn log(seen: &Arc<Mutex<Seen>>) -> Vec<String> {
        seen.lock().unwrap().log.clone()
    }

    fn look_again(seen: &Arc<Mutex<Seen>>, idle: u64) {
        let waiting = {
            let mut s = seen.lock().unwrap();
            s.idle = Some(Duration::from_secs(idle));
            std::mem::take(&mut s.waiting)
        };
        waiting.into_iter().for_each(|(_, run)| run());
    }

    #[test]
    fn it_tells_once_and_never_what_the_task_is() {
        let (a, seen, _) = start(60);
        a.task(&task(1, TaskState::Running));
        for _ in 0..3 {
            a.task(&task(1, TaskState::Done));
        }
        assert_eq!(log(&seen), ["A task has ended."]);
        a.task(&task(2, TaskState::Running));
        assert_eq!(log(&seen)[1..], ["cleared"]);
        a.task(&task(2, TaskState::Failed));
        a.task(&TaskInfo {
            paused: true,
            ..task(3, TaskState::Stopped)
        });
        assert_eq!(log(&seen)[2..], ["A task has ended.", "A task waits for your answer."]);
    }

    #[test]
    fn off_or_at_the_computer_it_says_nothing() {
        let (a, seen, settings) = start(60);
        settings.update(|s| s.away_notices = false).unwrap();
        a.task(&task(1, TaskState::Done));
        a.asks(true);
        assert!(log(&seen).is_empty() && seen.lock().unwrap().waiting.is_empty());

        let (a, seen, _) = start(4);
        a.task(&task(1, TaskState::Done));
        assert_eq!(seen.lock().unwrap().waiting[0].0, Duration::from_millis(26_500));
        look_again(&seen, 3);
        assert!(log(&seen).is_empty(), "still there");

        seen.lock().unwrap().idle = None;
        a.task(&task(2, TaskState::Done));
        assert!(log(&seen).is_empty(), "the system does not say");
    }

    #[test]
    fn the_second_look_speaks_for_the_newest_only() {
        let (a, seen, settings) = start(0);
        a.asks(true);
        a.asks(true);
        assert_eq!(seen.lock().unwrap().waiting.len(), 1);
        a.asks(false); // answered
        look_again(&seen, 31);
        assert!(log(&seen).is_empty());

        seen.lock().unwrap().idle = Some(Duration::ZERO);
        a.asks(true);
        look_again(&seen, 31);
        assert_eq!(log(&seen), ["A task waits for your answer."]);
        a.asks(false);
        assert_eq!(log(&seen)[1..], ["cleared"]);

        seen.lock().unwrap().idle = Some(Duration::ZERO);
        a.task(&task(1, TaskState::Done));
        settings.update(|s| s.away_notices = false).unwrap();
        look_again(&seen, 31);
        assert_eq!(log(&seen).len(), 2, "turned off in between");
    }

    #[test]
    fn it_speaks_the_language_of_the_app() {
        let (a, seen, settings) = start(60);
        a.set_system_language(Lang::Nl);
        a.task(&task(1, TaskState::Done));
        for l in Lang::ALL {
            settings.update(|s| s.language = l.code().into()).unwrap();
            assert_eq!(a.language(), l, "the picked language, not the system's");
        }
        settings.update(|s| s.language = String::new()).unwrap();
        assert_eq!(a.language(), Lang::Nl);
        settings.update(|s| s.language = "en".into()).unwrap();
        a.task(&task(2, TaskState::Done));
        let l = log(&seen);
        assert_ne!(l[0], l[1]);
        assert_eq!(l[1], "A task has ended.");
    }
}
