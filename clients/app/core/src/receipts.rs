//! What the receipt window shows: the newest receipt, tasks that were cut off,
//! a running undo and how it went. The same rules as the Mac app's
//! ReceiptModel.swift; the words are in the locale files. Pure data, tested
//! without a window.

use std::io::Write;
use std::path::Path;
use std::time::{Duration, Instant};

use openpa_client_core::protocol::undo::{LineState, Receipt, SaidPart, UndoReport};
use openpa_client_core::runner::{UndoAsk, UndoError};
use openpa_client_core::ui::UiEvent;
use serde::Serialize;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Working {
    Last,
    Everything,
    Demo,
}

/// Why an undo ended without its report. `detail` is the brain's own sentence.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Problem {
    pub code: &'static str,
    pub detail: Option<String>,
}

/// Why "Undo last" is off while older changes can still be undone: it is about
/// the newest change and never undoes an older one instead.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Blocked {
    Final,
    Unclear,
}

/// A yes to the undo shortcut counts only after this: a key that was on its
/// way to another app when the card came up is not an answer.
pub const SETTLE: Duration = Duration::from_millis(700);

/// The undo shortcut was pressed.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Asking {
    /// Nothing is shown yet.
    Waiting,
    /// The card with this receipt asks.
    Shown,
}

/// What pressing the undo shortcut leads to. Never an undo.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum Pressed {
    /// Ask the brain what the last task changed.
    Look,
    /// The card gets the keyboard.
    Focus,
    Nothing,
}

#[derive(Debug, Clone, Default, PartialEq, Serialize)]
pub struct ReceiptsModel {
    pub asking: Option<Asking>,
    #[serde(skip)]
    since: Option<Instant>,
    /// The newest finished task that changed something.
    pub receipt: Option<Receipt>,
    pub blocked: Option<Blocked>,
    /// Tasks a crash or a quit cut off, first question first.
    pub interrupted: Vec<Receipt>,
    pub working: Option<Working>,
    pub report: Option<UndoReport>,
    pub problem: Option<Problem>,
    /// What the demo said while it ran, for the first-run page.
    pub said: Vec<SaidPart>,
    /// The brain is ours, so it keeps a journal for us.
    pub available: bool,
    /// The window is open.
    pub visible: bool,
    pub rev: u64,
    /// The undo shortcut as shown to the user, while it works.
    pub keys: Option<String>,
    #[serde(skip)]
    undoing: Option<String>,
    /// The cut-off task the user started again, until the brain took it.
    #[serde(skip)]
    starting: Option<String>,
}

/// Write the shown receipt as a new file in `dir`; its name. A file that is
/// already there is never replaced.
pub fn save(r: &Receipt, dir: &Path) -> Result<String, String> {
    let file = r.file.as_ref().ok_or("this receipt can't be saved")?;
    let plain = |c: char| c.is_ascii_alphanumeric() || " .-".contains(c);
    let stem = match file.name.strip_suffix(".txt") {
        Some(s) if (1..=80).contains(&s.len()) && s.starts_with("Open PA receipt") && s.chars().all(plain) => s,
        _ => "Open PA receipt",
    };
    for n in 1..100 {
        let name = if n == 1 {
            format!("{stem}.txt")
        } else {
            format!("{stem} ({n}).txt")
        };
        let mut open = std::fs::OpenOptions::new();
        match open.write(true).create_new(true).open(dir.join(&name)) {
            Ok(mut f) => {
                return f
                    .write_all(file.text.as_bytes())
                    .and_then(|()| f.sync_all())
                    .map(|()| name)
                    .map_err(|e| e.to_string());
            }
            Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => {}
            Err(e) => return Err(e.to_string()),
        }
    }
    Err("too many receipts with this name".into())
}

pub fn blocked(r: &Receipt) -> Option<Blocked> {
    let newest = r
        .lines
        .iter()
        .rfind(|l| !matches!(l.state, LineState::Undone | LineState::NotDone))?;
    match (r.can_undo > 0 && !newest.can_undo, newest.state) {
        (false, _) => None,
        (true, LineState::Unclear) => Some(Blocked::Unclear),
        (true, _) => Some(Blocked::Final),
    }
}

impl ReceiptsModel {
    pub fn has_card(&self) -> bool {
        !self.interrupted.is_empty()
            || self.receipt.is_some()
            || self.working.is_some()
            || self.report.is_some()
            || self.problem.is_some()
    }

    pub fn can_undo(&self) -> bool {
        self.available && self.working.is_none() && self.receipt.as_ref().is_some_and(|r| r.can_undo > 0)
    }

    pub fn can_undo_last(&self) -> bool {
        self.can_undo() && self.blocked.is_none()
    }

    /// The first cut-off task, when the brain offers to start it again.
    pub fn can_start_again(&self) -> Option<&Receipt> {
        let r = self.interrupted.first()?;
        let offered = r.again == Some(true) && r.again_in.is_some();
        (self.available && self.working.is_none() && self.starting.is_none() && offered).then_some(r)
    }

    /// The card makes way: the keyboard goes back to the user's app.
    pub(crate) fn starting(&mut self, task: &str) {
        self.starting = Some(task.into());
        self.problem = None;
        self.visible = false;
        self.rev += 1;
    }

    /// The end of any task. One the brain never took is still offered, and the
    /// card says why it did not start (`why`: none after the user's own stop).
    pub(crate) fn started(&mut self, why: Option<String>) {
        if self.starting.take().is_some() {
            self.problem = why.map(|w| Problem {
                code: "refused",
                detail: Some(w),
            });
            self.visible = true;
            self.rev += 1;
        }
    }

    /// True: something changed.
    pub fn apply(&mut self, e: &UiEvent) -> bool {
        match e {
            UiEvent::Receipt { receipt } => self.received(receipt),
            UiEvent::UndoReport { report } => {
                if let Some(task) = self.undoing.take()
                    && !report.stopped
                {
                    self.interrupted.retain(|r| r.task != task);
                }
                self.working = None;
                self.problem = None;
                self.report = Some(report.clone());
                self.visible = true;
            }
            UiEvent::UndoRecover { tasks } => {
                self.interrupted = tasks.clone();
                if let Some(task) = &self.starting {
                    // Every session names the cut-off tasks first. Not while this one starts.
                    if tasks.iter().any(|r| r.task == *task) {
                        self.rev += 1;
                        return true;
                    }
                    self.starting = None; // it runs now
                }
                if !tasks.is_empty() {
                    self.asking = None; // that card asks something else
                }
                self.visible |= !tasks.is_empty();
            }
            UiEvent::Say { text, say } if self.working == Some(Working::Demo) => self.said.push(SaidPart {
                text: text.clone(),
                say: say.clone(),
            }),
            _ => return false,
        }
        self.rev += 1;
        true
    }

    fn received(&mut self, r: &Receipt) {
        let same = self.receipt.as_ref().is_some_and(|old| old.task == r.task);
        if self.asking == Some(Asking::Waiting) && self.interrupted.is_empty() {
            self.report = None;
            self.problem = None;
            (self.asking, self.since) = (Some(Asking::Shown), Some(Instant::now()));
        } else if !same {
            self.asking = None; // a yes is only for the task that was shown
        }
        // A task that changed nothing needs no card, unless it is the one shown.
        if r.lines.is_empty() && !same {
            return;
        }
        // A cut-off task that was partly undone: its card shows what is left.
        if let Some(old) = self.interrupted.iter_mut().find(|old| old.task == r.task) {
            *old = r.clone();
        }
        if !same {
            // The demo reports first.
            if self.report.as_ref().is_some_and(|p| p.task != r.task) {
                self.report = None;
            }
            self.problem = None;
        }
        self.blocked = blocked(r);
        self.receipt = Some(r.clone());
        self.visible = true;
    }

    /// A task starts: the card makes way, unless something is still open in it.
    pub fn task_started(&mut self) {
        if self.working.is_none() && self.interrupted.is_empty() {
            self.asking = None;
            self.visible = false;
            self.rev += 1;
        }
    }

    /// The undo shortcut. Pressed again, or held, it still only shows. `busy`:
    /// a task runs or the brain starts again.
    pub(crate) fn press(&mut self, busy: bool) -> Pressed {
        if self.working.is_none() && self.interrupted.is_empty() {
            match self.asking {
                Some(Asking::Waiting) => return Pressed::Nothing,
                Some(Asking::Shown) => return Pressed::Focus,
                None => {}
            }
            if self.available && !busy {
                self.asking = Some(Asking::Waiting);
                self.rev += 1;
                return Pressed::Look;
            }
            self.tell(if self.available { "busy" } else { "unavailable" }, None);
        }
        self.visible = true;
        self.rev += 1;
        Pressed::Focus
    }

    /// The shortcut found nothing to show. False: nobody waits for it any more.
    pub(crate) fn nothing_to_show(&mut self, e: UndoError) -> bool {
        if self.asking != Some(Asking::Waiting) {
            return false;
        }
        self.asking = None;
        match e {
            UndoError::Refused(why) => self.tell("refused", Some(why)),
            UndoError::Unavailable(_) => self.tell("unavailable", None),
            _ => self.tell("no_preview", None),
        }
        self.visible = true;
        self.rev += 1;
        true
    }

    fn tell(&mut self, code: &'static str, detail: Option<String>) {
        self.report = None;
        self.problem = Some(Problem { code, detail });
    }

    /// The yes counts: this card asks, long enough, and something can go back.
    pub(crate) fn can_confirm(&self) -> bool {
        self.asking == Some(Asking::Shown) && self.can_undo() && self.since.is_some_and(|t| t.elapsed() >= SETTLE)
    }

    pub(crate) fn begin(&mut self, ask: &UndoAsk, of_interrupted: bool) {
        self.working = match ask {
            UndoAsk::Last => Some(Working::Last),
            UndoAsk::Task(_) | UndoAsk::Asked(_) => Some(Working::Everything),
            UndoAsk::Demo => Some(Working::Demo),
            _ => None,
        };
        self.undoing = match ask {
            UndoAsk::Task(t) if of_interrupted => Some(t.clone()),
            _ => None,
        };
        if self.working.is_some() {
            self.asking = None;
            self.report = None;
            self.problem = None;
            self.said.clear();
            self.visible = true;
        }
        if let UndoAsk::Keep(task) = ask {
            self.interrupted.retain(|r| r.task != *task);
            self.visible &= self.has_card();
        }
        self.rev += 1;
    }

    pub(crate) fn end(&mut self, ask: &UndoAsk, result: Result<(), UndoError>) {
        let was = self.working.take().is_some();
        self.undoing = None;
        if let Err(e) = result
            && was
        {
            let (code, detail) = match e {
                UndoError::Unavailable(why) => ("unavailable", Some(why)),
                UndoError::Refused(why) => ("refused", Some(why)),
                UndoError::Dropped(_) => ("dropped", None),
                UndoError::NoAnswer => ("no_answer", None),
                UndoError::Stopped => ("stopped", None),
            };
            self.problem = Some(Problem { code, detail });
            self.visible = true;
        } else if *ask == UndoAsk::Demo {
            self.problem = None;
        }
        self.rev += 1;
    }

    pub(crate) fn set_visible(&mut self, on: bool) {
        self.visible = on && self.has_card();
        if !on {
            self.asking = None;
        }
        self.rev += 1;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use openpa_client_core::protocol::undo::ReceiptLine;

    fn line(state: LineState, can_undo: bool) -> ReceiptLine {
        ReceiptLine {
            text: "Typed 3 characters into Title in Notes".into(),
            state,
            can_undo,
            approved: false,
            say: None,
        }
    }

    fn receipt(task: &str, lines: Vec<ReceiptLine>) -> Receipt {
        Receipt {
            task: task.into(),
            request: "do it".into(),
            outcome: "finished".into(),
            provider: "no AI".into(),
            local: true,
            sent: None,
            started: 1.0,
            can_undo: lines.iter().filter(|l| l.can_undo).count() as u32,
            file: None,
            cost: None,
            again: None,
            again_in: None,
            lines,
        }
    }

    fn report(task: &str, stopped: bool) -> UiEvent {
        UiEvent::UndoReport {
            report: UndoReport {
                task: task.into(),
                undone: 1,
                stopped,
                rows: vec![],
            },
        }
    }

    fn show(r: Receipt) -> UiEvent {
        UiEvent::Receipt { receipt: r }
    }

    #[test]
    fn a_cut_off_task_starts_again_once_and_a_refusal_brings_the_card_back() {
        use openpa_client_core::protocol::undo::AgainIn;
        let mut cut = receipt("a", vec![line(LineState::Unclear, false)]);
        let mut m = ReceiptsModel {
            available: true,
            ..Default::default()
        };
        m.apply(&UiEvent::UndoRecover {
            tasks: vec![cut.clone()],
        });
        assert!(
            m.visible && m.can_start_again().is_none(),
            "the brain does not offer it"
        );
        cut.again = Some(true);
        cut.again_in = Some(AgainIn {
            mode: "background".into(),
            app: "Notes".into(),
        });
        let offer = UiEvent::UndoRecover { tasks: vec![cut] };
        m.apply(&offer);
        assert!(m.can_start_again().is_some());
        m.starting("a");
        assert!(!m.visible && m.can_start_again().is_none(), "two clicks start it once");
        m.apply(&offer); // the new session names it first
        assert!(!m.visible);
        m.started(Some("This task ran in Notes.".into()));
        assert!(m.visible && m.can_start_again().is_some());
        let why = m.problem.clone().unwrap();
        assert_eq!(
            (why.code, why.detail.as_deref()),
            ("refused", Some("This task ran in Notes."))
        );
        m.starting("a");
        m.apply(&UiEvent::UndoRecover { tasks: vec![] }); // taken
        m.started(Some("it failed later".into()));
        assert!(m.interrupted.is_empty() && m.problem.is_none() && !m.visible);
    }

    #[test]
    fn undo_last_is_about_the_newest_change_only() {
        use LineState::*;
        for (lines, want) in [
            (vec![line(Done, true), line(Done, false)], Some(Blocked::Final)),
            (vec![line(Done, true), line(Unclear, false)], Some(Blocked::Unclear)),
            (vec![line(Done, false), line(Done, true)], None),
            (vec![line(Done, true), line(Undone, false), line(NotDone, false)], None),
            (vec![line(Done, false)], None), // nothing can be undone at all
        ] {
            assert_eq!(blocked(&receipt("t", lines.clone())), want, "{lines:?}");
        }
        let mut m = ReceiptsModel {
            available: true,
            ..Default::default()
        };
        m.apply(&show(receipt("t", vec![line(Done, true), line(Done, false)])));
        assert!(m.can_undo() && !m.can_undo_last());
    }

    #[test]
    fn a_task_without_changes_shows_no_card_and_a_new_task_puts_the_card_away() {
        let mut m = ReceiptsModel::default();
        m.apply(&show(receipt("t1", vec![])));
        assert!(!m.has_card() && !m.visible);
        m.apply(&show(receipt("t2", vec![line(LineState::Done, true)])));
        assert!(m.visible);
        m.task_started();
        assert!(!m.visible && m.has_card());
        m.set_visible(true);
        assert!(m.visible);
    }

    #[test]
    fn a_cut_off_task_stays_until_it_is_undone_or_kept() {
        let mut m = ReceiptsModel::default();
        let tasks = vec![
            receipt("a", vec![line(LineState::Done, true)]),
            receipt("b", vec![line(LineState::Done, true)]),
        ];
        m.apply(&UiEvent::UndoRecover { tasks });
        m.task_started();
        assert!(m.visible, "a question that is still open");
        m.begin(&UndoAsk::Task("a".into()), true);
        assert_eq!(m.working, Some(Working::Everything));
        m.apply(&report("a", true)); // stopped halfway: still a question
        assert_eq!(m.interrupted.len(), 2);
        m.begin(&UndoAsk::Task("a".into()), true);
        m.apply(&report("a", false));
        assert_eq!(m.interrupted.len(), 1);
        m.begin(&UndoAsk::Keep("b".into()), false);
        assert!(m.interrupted.is_empty() && m.working.is_none());
    }

    #[test]
    fn an_undo_that_did_not_report_says_so() {
        let mut m = ReceiptsModel::default();
        for (e, code) in [
            (UndoError::Stopped, "stopped"),
            (UndoError::NoAnswer, "no_answer"),
            (UndoError::Dropped("eof".into()), "dropped"),
            (UndoError::Refused("Another undo is running.".into()), "refused"),
        ] {
            m.begin(&UndoAsk::Last, false);
            assert!(m.problem.is_none());
            m.end(&UndoAsk::Last, Err(e));
            assert!(m.working.is_none());
            assert_eq!(m.problem.as_ref().unwrap().code, code);
        }
        // Looking for cut-off tasks is not something the user asked for.
        m.problem = None;
        m.begin(&UndoAsk::Recover, false);
        m.end(&UndoAsk::Recover, Err(UndoError::NoAnswer));
        assert!(m.problem.is_none());
    }

    fn asked() -> ReceiptsModel {
        let mut m = ReceiptsModel {
            available: true,
            ..Default::default()
        };
        assert_eq!(m.press(false), Pressed::Look);
        assert!(
            !m.visible,
            "nothing is shown, and no keyboard taken, before there is something to show"
        );
        m.apply(&show(receipt("t1", vec![line(LineState::Done, true)])));
        assert!(m.visible && m.asking == Some(Asking::Shown));
        m
    }

    /// As if the card had been up for `ms`.
    fn after(m: &mut ReceiptsModel, ms: u64) {
        m.since = Instant::now().checked_sub(Duration::from_millis(ms));
    }

    #[test]
    fn pressing_the_undo_shortcut_again_never_undoes() {
        let mut m = ReceiptsModel {
            available: true,
            ..Default::default()
        };
        assert_eq!(m.press(false), Pressed::Look);
        for _ in 0..5 {
            assert_eq!(m.press(false), Pressed::Nothing);
        }
        let mut m = asked();
        for ms in [0, 300, 5000] {
            after(&mut m, ms);
            assert_eq!(m.press(false), Pressed::Focus);
            assert!(m.asking == Some(Asking::Shown) && m.working.is_none());
        }
    }

    #[test]
    fn a_yes_too_soon_or_for_another_task_does_not_count() {
        let mut m = asked();
        assert!(!m.can_confirm());
        after(&mut m, 500);
        assert!(!m.can_confirm());
        after(&mut m, 700);
        assert!(m.can_confirm());
        m.apply(&show(receipt("t2", vec![line(LineState::Done, true)])));
        assert!(!m.can_confirm() && m.asking.is_none());
        // A new task, the close button and the lost keyboard end the question.
        let mut m = asked();
        after(&mut m, 5000);
        m.task_started();
        assert!(!m.can_confirm());
        let mut m = asked();
        after(&mut m, 5000);
        m.set_visible(false);
        m.set_visible(true);
        assert!(!m.can_confirm());
        // Nothing in it can go back.
        let mut m = asked();
        after(&mut m, 5000);
        m.apply(&show(receipt("t1", vec![line(LineState::Done, false)])));
        assert!(m.asking.is_some() && !m.can_confirm());
    }

    #[test]
    fn the_undo_shortcut_says_why_there_is_nothing_to_show() {
        for (e, code) in [
            (UndoError::Refused("There is nothing to undo.".into()), "refused"),
            (UndoError::Unavailable("x".into()), "unavailable"),
            (UndoError::NoAnswer, "no_preview"),
            (UndoError::Dropped("eof".into()), "no_preview"),
        ] {
            let mut m = ReceiptsModel {
                available: true,
                ..Default::default()
            };
            assert!(!m.nothing_to_show(UndoError::NoAnswer), "not asked");
            m.press(false);
            assert!(m.nothing_to_show(e) && m.visible && m.asking.is_none());
            assert_eq!(m.problem.unwrap().code, code);
        }
        for (available, code) in [(false, "unavailable"), (true, "busy")] {
            let mut m = ReceiptsModel {
                available,
                ..Default::default()
            };
            assert_eq!(m.press(true), Pressed::Focus);
            assert!(m.visible && m.asking.is_none());
            assert_eq!(m.problem.unwrap().code, code);
        }
        // A card that already asks something else gets the keyboard.
        let mut m = ReceiptsModel {
            available: true,
            ..Default::default()
        };
        m.apply(&UiEvent::UndoRecover {
            tasks: vec![receipt("a", vec![line(LineState::Done, true)])],
        });
        assert_eq!(m.press(false), Pressed::Focus);
        assert!(m.asking.is_none() && m.problem.is_none());
    }

    #[test]
    fn what_the_demo_says_is_kept_for_the_first_page() {
        let say = |text: &str| UiEvent::Say {
            text: text.into(),
            say: None,
        };
        let mut m = ReceiptsModel::default();
        assert!(!m.apply(&say("a task's words")));
        m.begin(&UndoAsk::Demo, false);
        assert!(m.apply(&say("Made 7 folders.")) && m.apply(&say("Undid it.")));
        m.end(&UndoAsk::Demo, Ok(()));
        assert_eq!(
            m.said.iter().map(|s| s.text.as_str()).collect::<Vec<_>>(),
            ["Made 7 folders.", "Undid it."]
        );
        m.begin(&UndoAsk::Demo, false);
        assert!(m.said.is_empty());
    }

    #[test]
    fn the_demo_keeps_its_report_beside_its_receipt() {
        let mut m = ReceiptsModel::default();
        m.begin(&UndoAsk::Demo, false);
        m.apply(&report("demo", false));
        m.apply(&show(receipt("demo", vec![line(LineState::Undone, false)])));
        m.end(&UndoAsk::Demo, Ok(()));
        assert!(m.report.is_some() && m.receipt.is_some() && m.problem.is_none());
        // The next task's receipt replaces both.
        m.apply(&show(receipt("t", vec![line(LineState::Done, true)])));
        assert!(m.report.is_none());
    }

    #[test]
    fn a_saved_receipt_is_a_new_file_with_a_plain_name() {
        use openpa_client_core::protocol::undo::ReceiptFile;
        let dir = std::env::temp_dir().join(format!("openpa-receipt-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let mut r = receipt("t", vec![]);
        assert!(save(&r, &dir).is_err(), "an older brain sends no text");
        let mut with = |name: &str| {
            r.file = Some(ReceiptFile {
                name: name.into(),
                text: "Moved a.pdf\n".into(),
                holds: vec!["files".into()],
            });
            save(&r, &dir)
        };
        let name = "Open PA receipt 2026-12-27 18.30.txt";
        assert_eq!(with(name).unwrap(), name);
        assert_eq!(with(name).unwrap(), "Open PA receipt 2026-12-27 18.30 (2).txt");
        for bad in ["../../evil.txt", "Open PA receipt/../x.txt", "C:evil.txt", "a.exe", ""] {
            assert!(with(bad).unwrap().starts_with("Open PA receipt"), "{bad}");
        }
        assert_eq!(std::fs::read_dir(&dir).unwrap().count(), 7);
        assert_eq!(std::fs::read_to_string(dir.join(name)).unwrap(), "Moved a.pdf\n");
        std::fs::remove_dir_all(&dir).unwrap();
    }
}
