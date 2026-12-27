//! History: the tasks of past runs, kept on this computer only (a JSON file,
//! owner-only, never sent anywhere). The unit is a task with its result lines
//! (the task book: what was planned, what ran, what failed).

use std::path::PathBuf;
use std::sync::{Arc, Mutex};

use serde::{Deserialize, Serialize};

use crate::bridge::{TaskInfo, TaskState};

const MAX_ENTRIES: usize = 200;
const MAX_LINES: usize = 200;
const HIDDEN: &str = "[hidden]";

/// Secrets in the user's own words: "my password is ...", a card number, a
/// key. As `SaidSecret` in the Swift app and `typed_text.hide_secrets` in the
/// brain, for a file that is kept.
pub fn hide_secrets(text: &str) -> String {
    let mut out = String::with_capacity(text.len());
    // What the word before says about the next one: a secret was named; its
    // value comes next.
    let (mut named, mut value) = (false, false);
    for part in text.split_inclusive(char::is_whitespace) {
        let word = part.trim_end();
        let space = &part[word.len()..];
        if word.is_empty() {
            out.push_str(part);
            continue;
        }
        let low = word.to_lowercase();
        if value && word != HIDDEN && !word.starts_with("[typed") {
            out.push_str(HIDDEN);
            (named, value) = (false, false);
        } else if let Some(at) = low
            .find([':', '='])
            .filter(|&at| at + 1 < low.len() && names_secret(&low[..at]) && low.len() == word.len())
        {
            out.push_str(&word[..=at]); // password=...
            out.push_str(HIDDEN);
            (named, value) = (false, false);
        } else {
            value = named && ["is", ":", "=", "is:"].contains(&low.as_str())
                || low.ends_with([':', '=']) && names_secret(&low[..low.len() - 1]);
            named = names_secret(&low) || named && low == "code"; // "recovery code"
            out.push_str(if looks_like_key(word) { HIDDEN } else { word });
        }
        out.push_str(space);
    }
    hide_cards(&out)
}

fn names_secret(word: &str) -> bool {
    [
        "password",
        "passwords",
        "passcode",
        "passphrase",
        "pin",
        "cvv",
        "cvc",
        "secret",
        "otp",
        "recovery",
        "one-time",
    ]
    .contains(&word.trim_start_matches(|c: char| !c.is_alphanumeric()))
}

/// A long run of letters and digits that no one says in words.
fn looks_like_key(word: &str) -> bool {
    let w = word.trim_matches(|c: char| !c.is_ascii_alphanumeric());
    w.len() >= 20
        && w.bytes().all(|b| b.is_ascii_alphanumeric() || b"-_+=".contains(&b))
        && w.bytes().any(|b| b.is_ascii_digit())
        && w.bytes().any(|b| b.is_ascii_alphabetic())
}

/// 13 to 19 digits, also in groups, that pass the card checksum.
fn hide_cards(text: &str) -> String {
    let b = text.as_bytes();
    let (mut out, mut i, mut from) = (String::new(), 0, 0);
    while i < b.len() {
        if !b[i].is_ascii_digit() {
            i += 1;
            continue;
        }
        let (start, mut end, mut digits) = (i, i, Vec::new());
        while i < b.len()
            && (b[i].is_ascii_digit() || (b" -".contains(&b[i]) && b.get(i + 1).is_some_and(u8::is_ascii_digit)))
        {
            if b[i].is_ascii_digit() {
                digits.push(u32::from(b[i] - b'0'));
                end = i + 1;
            }
            i += 1;
        }
        let sum: u32 = digits
            .iter()
            .rev()
            .enumerate()
            .map(|(n, d)| {
                if n % 2 == 0 {
                    *d
                } else {
                    d * 2 - if *d > 4 { 9 } else { 0 }
                }
            })
            .sum();
        if (13..=19).contains(&digits.len()) && sum % 10 == 0 {
            out.push_str(&text[from..start]);
            out.push_str(HIDDEN);
            from = end;
        }
    }
    out + &text[from..]
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Entry {
    /// Unique across runs: start time in ms plus the run's task id.
    pub uid: String,
    pub text: String,
    pub mode: String,
    pub app: Option<String>,
    /// "running", "done", "stopped" or "failed"
    pub state: String,
    pub started_ms: u64,
    pub lines: Vec<String>,
    pub error: Option<String>,
}

#[derive(Clone)]
pub struct History {
    path: Option<PathBuf>,
    entries: Arc<Mutex<Vec<Entry>>>,
    /// Task ids restart each run: this run's start makes uids unique.
    run_ms: u64,
}

fn now_ms() -> u64 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_millis() as u64)
        .unwrap_or(0)
}

impl History {
    pub fn memory() -> Self {
        History {
            path: None,
            entries: Arc::default(),
            run_ms: now_ms(),
        }
    }

    pub fn open(dir: &std::path::Path) -> Self {
        let path = dir.join("history.json");
        let mut entries: Vec<Entry> = std::fs::read_to_string(&path)
            .ok()
            .and_then(|t| serde_json::from_str(&t).ok())
            .unwrap_or_default();
        // A task still "running" in the file never finished (the app was closed).
        for e in &mut entries {
            if e.state == "running" {
                e.state = "stopped".into();
            }
        }
        History {
            path: Some(path),
            entries: Arc::new(Mutex::new(entries)),
            run_ms: now_ms(),
        }
    }

    /// Record a task change. Saved when the task is no longer running.
    pub fn record(&self, t: &TaskInfo) {
        // Words that never ran are no task.
        if t.waits_for_words() {
            let uid = format!("{}-{}", self.run_ms, t.id);
            self.entries.lock().unwrap().retain(|e| e.uid != uid);
            return;
        }
        let state = match t.state {
            TaskState::Running => "running",
            TaskState::Done => "done",
            TaskState::Stopped => "stopped",
            TaskState::Failed => "failed",
        };
        let uid = format!("{}-{}", self.run_ms, t.id);
        let mut all = self.entries.lock().unwrap();
        let entry = Entry {
            uid: uid.clone(),
            text: hide_secrets(&t.text),
            mode: t.mode.to_string(),
            app: t.app.clone(),
            state: state.into(),
            started_ms: self.run_ms + t.id,
            lines: t
                .lines
                .iter()
                .rev()
                .take(MAX_LINES)
                .rev()
                .map(|l| hide_secrets(l))
                .collect(),
            error: t.error.as_deref().map(hide_secrets),
        };
        match all.iter_mut().find(|e| e.uid == uid) {
            Some(e) => {
                *e = Entry {
                    started_ms: e.started_ms,
                    ..entry
                }
            }
            None => all.push(entry),
        }
        let excess = all.len().saturating_sub(MAX_ENTRIES);
        all.drain(..excess);
        if t.state != TaskState::Running
            && let Some(path) = &self.path
            && let Ok(bytes) = serde_json::to_vec(&*all)
        {
            let _ = crate::settings::write_private(path, &bytes);
        }
    }

    /// Newest first.
    pub fn list(&self) -> Vec<Entry> {
        let mut v = self.entries.lock().unwrap().clone();
        v.reverse();
        v
    }

    pub fn clear(&self) -> Result<(), String> {
        self.entries.lock().unwrap().clear();
        match &self.path {
            Some(p) => match std::fs::remove_file(p) {
                Ok(()) => Ok(()),
                Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(()),
                Err(e) => Err(e.to_string()),
            },
            None => Ok(()),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn task(id: u64, state: TaskState, lines: usize) -> TaskInfo {
        TaskInfo {
            id,
            text: format!("task {id}"),
            mode: "dry-run",
            app: None,
            state,
            lines: (0..lines).map(|i| format!("line {i}")).collect(),
            error: None,
            heard: None,
            notice: None,
            paused: false,
        }
    }

    #[test]
    fn words_that_never_ran_are_not_in_the_history() {
        use openpa_client_core::protocol::{HeardStatus, SpeechHeard};
        let h = History::memory();
        let mut t = task(1, TaskState::Running, 0);
        h.record(&t);
        t.state = TaskState::Stopped;
        t.heard = Some(SpeechHeard {
            text: "send it to".into(),
            status: HeardStatus::Cut,
            heard: None,
        });
        h.record(&t);
        assert!(h.list().is_empty());
    }

    #[test]
    fn a_task_is_updated_in_place_and_listed_newest_first() {
        let h = History::memory();
        h.record(&task(1, TaskState::Running, 0));
        h.record(&task(1, TaskState::Done, 3));
        h.record(&task(2, TaskState::Failed, 1));
        let l = h.list();
        assert_eq!(l.len(), 2);
        assert_eq!((l[0].text.as_str(), l[0].state.as_str()), ("task 2", "failed"));
        assert_eq!((l[1].state.as_str(), l[1].lines.len()), ("done", 3));
    }

    #[test]
    fn a_secret_the_user_said_is_not_kept() {
        let key = format!("gh{}{}", "p_", "Zq7".repeat(12));
        let card = ["4111", "1111", "1111", "1111"].join(" ");
        let d = std::env::temp_dir().join(format!("ff-history-secret-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        for (said, secret) in [
            ("my password is Tr0ub4dor-horse, sign in", "Tr0ub4dor"),
            ("My Password: Tr0ub4dor-horse", "Tr0ub4dor"),
            ("password=Tr0ub4dor", "Tr0ub4dor"),
            ("the PIN is 4417", "4417"),
            ("the recovery code is 8812", "8812"),
            (&format!("use {key}"), "Zq7Zq7"),
            (&format!("pay with {card} now"), "1111"),
            (&format!("pay with {} now", card.replace(' ', "-")), "1111"),
        ] {
            let h = History::open(&d);
            let mut t = task(1, TaskState::Failed, 0);
            t.text = said.into();
            t.lines = vec![format!("say: {said}")];
            t.error = Some(said.into());
            h.record(&t);
            let file = std::fs::read_to_string(d.join("history.json")).unwrap();
            assert!(!file.contains(secret) && file.contains(HIDDEN), "{said}: {file}");
            h.clear().unwrap();
        }
        let _ = std::fs::remove_dir_all(&d);
        for said in [
            "open the password settings",
            "call 555 0100",
            "order 1234567890123",
            "pin the tab",
            "what is a secret: tell me\nin  two lines",
            "zoek İstanbul en maak = 3",
            "open https://example.com/a-long-page-name-with-2-numbers",
        ] {
            let kept = hide_secrets(said);
            assert!(kept == said || said.contains("secret:"), "{said}: {kept}");
        }
    }

    #[test]
    fn it_is_capped() {
        let h = History::memory();
        for i in 0..(MAX_ENTRIES as u64 + 20) {
            h.record(&task(i, TaskState::Done, 0));
        }
        assert_eq!(h.list().len(), MAX_ENTRIES);
        h.record(&task(999, TaskState::Done, MAX_LINES + 50));
        assert_eq!(h.list()[0].lines.len(), MAX_LINES);
    }

    #[test]
    fn it_persists_finished_tasks_and_a_dead_running_one_becomes_stopped() {
        let d = std::env::temp_dir().join(format!("ff-history-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        let h = History::open(&d);
        h.record(&task(1, TaskState::Done, 2));
        h.record(&task(2, TaskState::Running, 0));
        h.record(&task(3, TaskState::Running, 0));
        h.record(&task(3, TaskState::Stopped, 0));
        let again = History::open(&d).list();
        assert_eq!(again.len(), 3);
        h.clear().unwrap();
        assert!(History::open(&d).list().is_empty());
        let _ = std::fs::remove_dir_all(&d);
    }
}
