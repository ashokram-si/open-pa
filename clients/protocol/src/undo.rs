//! Undo and receipts, as the client sees them (`docs/architecture.md`,
//! `protocol/README.md`). A password field never has a value, a label or a
//! length in any of these.

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};

use crate::WireCommand;

/// A value undo keeps: a text or the name of a choice, or on and off.
#[derive(Serialize, Deserialize, Debug, Clone, PartialEq, Eq)]
#[serde(untagged)]
pub enum UndoValue {
    On(bool),
    Text(String),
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

/// `undo.keep` and `receipt.get`.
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
    Unknown,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct UndoReportRow {
    pub action: String,
    pub kind: String,
    pub outcome: RowOutcome,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub reason: Option<String>,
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
    #[serde(rename = "unclear")]
    Unclear,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct ReceiptLine {
    pub text: String,
    pub state: LineState,
    pub can_undo: bool,
    pub approved: bool,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct Receipt {
    pub task: String,
    pub request: String,
    pub outcome: String,
    pub provider: String,
    pub local: bool,
    /// None: the task was cut off, so nobody counted.
    pub sent: Option<BTreeMap<String, u64>>,
    pub started: f64,
    pub lines: Vec<ReceiptLine>,
    pub can_undo: u32,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct ReceiptShow {
    pub receipt: Receipt,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct UndoRecover {
    pub tasks: Vec<Receipt>,
}
