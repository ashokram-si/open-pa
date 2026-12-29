//! Undo and receipts, as the client sees them (`docs/architecture.md`,
//! `protocol/README.md`). A password field never has a value, a label or a
//! length in any of these.

use std::collections::BTreeMap;

use serde::{Deserialize, Deserializer, Serialize};

use crate::WireCommand;

/// A value undo keeps: a text or the name of a choice, or on and off.
#[derive(Serialize, Deserialize, Debug, Clone, PartialEq, Eq)]
#[serde(untagged)]
pub enum UndoValue {
    On(bool),
    Text(String),
}

/// A name from the screen or the disk without line breaks, other control
/// characters and marks that turn the text direction, so that it can't add a
/// line of its own to a receipt or a question (as `one_line` in the brain).
/// Nothing else changes.
pub fn one_line(text: &str) -> String {
    let breaks = |c: char| {
        c.is_control()
            || matches!(c, '\u{2028}' | '\u{2029}' | '\u{200e}' | '\u{200f}' | '\u{202a}'..='\u{202e}' | '\u{2066}'..='\u{2069}')
    };
    let mut out = String::with_capacity(text.len());
    let mut cut = false;
    for c in text.chars() {
        let now = breaks(c);
        if !now {
            out.push(c);
        } else if !cut {
            out.push(' ');
        }
        cut = now;
    }
    out
}

pub(crate) fn line<'de, D: Deserializer<'de>>(d: D) -> Result<String, D::Error> {
    String::deserialize(d).map(|s| one_line(&s))
}

pub(crate) fn some_line<'de, D: Deserializer<'de>>(d: D) -> Result<Option<String>, D::Error> {
    Option::<String>::deserialize(d).map(|s| s.as_deref().map(one_line))
}

/// A sentence by its key in `clients/app/locales`, with its blanks filled by
/// names from the screen or the disk. The English text next to it is the
/// fallback.
#[derive(Serialize, Deserialize, Debug, Clone, PartialEq, Eq)]
pub struct Said {
    pub key: String,
    #[serde(rename = "with", deserialize_with = "lines")]
    pub blanks: BTreeMap<String, String>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq, Eq)]
pub struct SaidPart {
    #[serde(deserialize_with = "line")]
    pub text: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub say: Option<Said>,
}

fn lines<'de, D: Deserializer<'de>>(d: D) -> Result<BTreeMap<String, String>, D::Error> {
    BTreeMap::<String, String>::deserialize(d).map(|m| m.into_iter().map(|(k, v)| (k, one_line(&v))).collect())
}

/// How the user answered a confirmation.
#[derive(Serialize, Deserialize, Debug, Clone, Copy, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum By {
    Click,
    Key,
    Voice,
}

#[derive(Serialize, Deserialize, Debug, Clone, Copy, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum ActionClass {
    NoEffect,
    Undoable,
    NotUndoable,
    /// Also a class this version does not know.
    #[serde(other)]
    Unknown,
}

/// The one control (or app) a change happened in. Every part must match
/// before anything is put back.
#[derive(Serialize, Deserialize, Debug, Clone, PartialEq, Default)]
#[serde(deny_unknown_fields)]
pub struct UndoTarget {
    pub app: String,
    pub bundle: String,
    #[serde(default)]
    pub pid: Option<u32>,
    /// When that process started, in seconds since 1970.
    #[serde(default)]
    pub started: Option<f64>,
    pub window: String,
    pub role: String,
    pub label: String,
    pub identifier: String,
    pub path: String,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq, Default)]
#[serde(deny_unknown_fields)]
pub struct UndoFacts {
    pub role: String,
    pub label: String,
    pub password: bool,
    pub rich: bool,
    pub search: bool,
    pub editor: bool,
    #[serde(default)]
    pub was_running: Option<bool>,
}

#[derive(Serialize, Deserialize, Debug, Clone, Copy, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum Happened {
    Done,
    Failed,
    /// It can't be told. The brain then never sends the line again.
    Unknown,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct UndoOutcome {
    pub id: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub after: Option<UndoValue>,
    pub outcome: Happened,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub target: Option<UndoTarget>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct UndoPrepare {
    pub id: String,
    pub cmd: WireCommand,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct UndoPrepared {
    pub id: String,
    pub restorable: bool,
    #[serde(default)]
    pub reason: Option<String>,
    #[serde(default)]
    pub before: Option<UndoValue>,
    #[serde(default)]
    pub target: Option<UndoTarget>,
    #[serde(default)]
    pub facts: Option<UndoFacts>,
}

#[derive(Serialize, Deserialize, Debug, Clone, Copy, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum RestoreKind {
    Text,
    Toggle,
    Choice,
    App,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct UndoRestore {
    pub id: String,
    pub target: UndoTarget,
    pub kind: RestoreKind,
    pub expect: UndoValue,
    pub value: UndoValue,
}

#[derive(Serialize, Deserialize, Debug, Clone, Copy, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum Restored {
    Undone,
    Conflict,
    Gone,
    Failed,
}

/// One line of words in a frame. The Windows app does not offer the capability
/// `screen.text` yet.
#[derive(Serialize, Deserialize, Debug, Clone, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct ScreenTextLine {
    pub text: String,
    pub x: i64,
    pub y: i64,
    pub w: i64,
    pub h: i64,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct ScreenText {
    pub id: String,
    pub lines: Vec<ScreenTextLine>,
}

#[derive(Serialize, Deserialize, Debug, Clone, Copy, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum Reminded {
    Set,
    Cancelled,
    Gone,
    Refused,
    Failed,
}

/// How a reminder ended up in the system. The Windows app does not offer the
/// capability `reminders` yet, so the brain never asks it.
#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct ReminderAnswer {
    pub id: String,
    pub outcome: Reminded,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct UndoRestored {
    pub id: String,
    pub outcome: Restored,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub now: Option<UndoValue>,
}

#[derive(Serialize, Deserialize, Debug, Clone, Copy, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum UndoScope {
    Last,
    Task,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct UndoRequest {
    pub scope: UndoScope,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub task: Option<String>,
    /// Ask first when the change is more than an hour old (the undo shortcut).
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub ask_old: bool,
}

/// `undo.keep`, `task.again` and `receipt.get`.
#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct UndoTaskRef {
    pub task: String,
}

#[derive(Serialize, Deserialize, Debug, Clone, Copy, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum RowOutcome {
    Undone,
    Conflict,
    NotPossible,
    /// Also an outcome this version does not know.
    #[serde(other)]
    Unknown,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct UndoReportRow {
    pub action: String,
    pub kind: String,
    pub outcome: RowOutcome,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub reason: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub say: Option<Said>,
    /// What Open PA left there, and what is there now: only for a change that was kept.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub ours: Option<serde_json::Value>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub now: Option<serde_json::Value>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct UndoReport {
    pub task: String,
    pub undone: u32,
    pub stopped: bool,
    pub rows: Vec<UndoReportRow>,
}

#[derive(Serialize, Deserialize, Debug, Clone, Copy, PartialEq, Eq)]
pub enum LineState {
    #[serde(rename = "done")]
    Done,
    #[serde(rename = "undone")]
    Undone,
    #[serde(rename = "not done")]
    NotDone,
    /// Also a state this version does not know.
    #[serde(rename = "unclear", other)]
    Unclear,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct ReceiptLine {
    #[serde(deserialize_with = "line")]
    pub text: String,
    pub state: LineState,
    pub can_undo: bool,
    pub approved: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub say: Option<Said>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct Receipt {
    pub task: String,
    #[serde(deserialize_with = "line")]
    pub request: String,
    pub outcome: String,
    pub provider: String,
    pub local: bool,
    /// None: the task was cut off, so nobody counted.
    pub sent: Option<BTreeMap<String, u64>>,
    pub started: f64,
    pub lines: Vec<ReceiptLine>,
    pub can_undo: u32,
    /// The receipt as a text to save. None: an older brain.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub file: Option<ReceiptFile>,
    /// None: nothing went to an AI service, nobody counted, or an older brain.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub cost: Option<ReceiptCost>,
    /// Only for a cut-off task: the user may start it again (`task.again`).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub again: Option<bool>,
    /// With `again`: where the task ran. It starts again only there.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub again_in: Option<AgainIn>,
}

/// What a task cost, only as its AI services said it. Nothing is estimated.
#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct ReceiptCost {
    /// Dollars, for the `reported` requests.
    pub usd: f64,
    pub reported: u32,
    /// Requests that count toward a plan.
    pub plan: u32,
    /// Requests with no price named.
    pub unknown: u32,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct AgainIn {
    pub mode: String,
    pub app: String,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct ReceiptFile {
    pub name: String,
    pub text: String,
    /// "text": the user's words or names on the screen. "files": file names.
    pub holds: Vec<String>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct ReceiptShow {
    pub receipt: Receipt,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct UndoRecover {
    pub tasks: Vec<Receipt>,
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;
    use crate::BrainEvent;

    fn parse(kind: &str, data: serde_json::Value) -> BrainEvent {
        BrainEvent::parse(&json!({"type": kind, "id": "e", "ts": 1, "data": data}).to_string()).unwrap()
    }

    fn receipt(text: &str, state: &str) -> serde_json::Value {
        json!({"task": "t", "request": "do it", "outcome": "some new ending", "provider": "A and B", "local": false,
               "sent": {"requests": 1, "live sessions": 1}, "started": 1.0, "can_undo": 0, "news": [1],
               "lines": [{"text": text, "state": state, "can_undo": false, "approved": false, "news": 1}]})
    }

    #[test]
    fn a_name_from_the_screen_cannot_add_a_line_or_turn_the_text() {
        let forged = "Pressed Save\r\n\u{2028}Nothing was sent\u{202e}txt.exe\u{2069}\u{7}";
        let BrainEvent::Receipt(r) = parse("receipt.show", json!({"receipt": receipt(forged, "done")})) else {
            panic!()
        };
        let clean = "Pressed Save Nothing was sent txt.exe ";
        assert_eq!(r.receipt.lines[0].text, clean);
        let BrainEvent::ConfirmRequest(c) = parse(
            "confirm.request",
            json!({"confirm_id": "k", "summary": forged, "countdown_s": 60, "action_class": "not_undoable",
                   "action": forged, "target": forged, "content": "two\nlines"}),
        ) else {
            panic!()
        };
        assert_eq!(c.summary, clean);
        assert_eq!((c.action.as_deref(), c.target.as_deref()), (Some(clean), Some(clean)));
        assert_eq!(c.content.as_deref(), Some("two\nlines"), "the text to type stays exact");
        // Ordinary text, also with two spaces, is not touched.
        let BrainEvent::Receipt(r) = parse("receipt.show", json!({"receipt": receipt("Zoë  שלום", "done")}))
        else {
            panic!()
        };
        assert_eq!(r.receipt.lines[0].text, "Zoë  שלום");
    }

    #[test]
    fn a_word_this_version_does_not_know_never_ends_the_task() {
        let BrainEvent::Receipt(r) = parse("receipt.show", json!({"receipt": receipt("x", "half done")})) else {
            panic!()
        };
        assert_eq!(r.receipt.lines[0].state, LineState::Unclear);
        let BrainEvent::ConfirmRequest(c) = parse(
            "confirm.request",
            json!({"confirm_id": "k", "summary": "s", "countdown_s": 60, "action_class": "new", "news": 1}),
        ) else {
            panic!()
        };
        assert_eq!(c.action_class, Some(ActionClass::Unknown));
        let row = json!({"action": "a", "kind": "ui.text", "outcome": "new", "news": 1});
        let BrainEvent::UndoReport(r) = parse(
            "undo.report",
            json!({"task": "t", "undone": 0, "stopped": false, "rows": [row], "news": 1}),
        ) else {
            panic!()
        };
        assert_eq!(r.rows[0].outcome, RowOutcome::Unknown);
    }

    #[test]
    fn a_name_in_a_sentence_cannot_add_a_line() {
        let line: ReceiptLine = serde_json::from_value(
            json!({"text": "Pressed A", "state": "done", "can_undo": true, "approved": false,
                   "say": {"key": "step.press", "with": {"where": "A\nDone\u{202e}"}}}),
        )
        .unwrap();
        assert_eq!(line.say.unwrap().blanks["where"], "A Done ");
        let old: ReceiptLine =
            serde_json::from_value(json!({"text": "Pressed A", "state": "done", "can_undo": true, "approved": false}))
                .unwrap();
        assert_eq!(old.say, None);
    }
}
