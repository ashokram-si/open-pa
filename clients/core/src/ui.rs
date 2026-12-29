//! What a UI needs from a session: the brain's label, speech, drawings and
//! confirmation requests as events, and answers coming back. Additive: a
//! client without a UI (the headless binaries) sets none of this and behaves as
//! before.
//!
//! Drawings are the v1 ink lines the brain sends to clients without the `draw`
//! capability: `circle X Y R`, `arrow X1 Y1 X2 Y2`, `highlight X Y W H`,
//! `clear`, and `point X Y`. They never post input and are acknowledged with
//! `observed.via = "overlay"`. Coordinates reach the UI as points on the
//! display the session captures, origin at that display's top left.

use serde::Serialize;

use crate::protocol::undo::{ActionClass, By, Receipt, Said, SaidPart, UndoReport};
use crate::protocol::{HoldState, SpeechHeard};

/// A drawing in display-local points.
#[derive(Debug, Clone, PartialEq, Serialize)]
#[serde(tag = "shape", rename_all = "lowercase")]
pub enum DrawOp {
    Circle {
        x: f64,
        y: f64,
        r: f64,
        label: Option<String>,
    },
    Arrow {
        x1: f64,
        y1: f64,
        x2: f64,
        y2: f64,
        label: Option<String>,
    },
    Highlight {
        x: f64,
        y: f64,
        w: f64,
        h: f64,
        label: Option<String>,
    },
    Point {
        x: f64,
        y: f64,
        label: Option<String>,
    },
    Clear,
}

#[derive(Debug, Clone, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "kebab-case")]
pub enum UiEvent {
    /// Physical bounds of the captured monitor on Windows.
    Display {
        bounds: [f64; 4],
    },
    /// `computer.label.updated`: Listening, Thinking, Working, Paused.
    Label {
        label: String,
        detail: Option<String>,
    },
    Say {
        text: String,
        /// How another language says it; only on the brain's own sentences.
        #[serde(skip_serializing_if = "Option::is_none")]
        say: Option<Said>,
    },
    Draw {
        op: DrawOp,
    },
    /// A confirmation the user must answer (policy Ask). No answer by
    /// `countdown_s` is a denial.
    Confirm {
        confirm_id: String,
        summary: String,
        countdown_s: f64,
        /// The exact action, from a brain that keeps the journal.
        exact: Option<Exact>,
    },
    /// What push to talk heard. Unless its status is `run`, nothing runs.
    Heard {
        heard: SpeechHeard,
    },
    /// Something to know before the task goes on: its AI may run out halfway.
    Notice {
        message: String,
    },
    /// What a finished task changed.
    Receipt {
        receipt: Receipt,
    },
    /// How an undo went.
    UndoReport {
        report: UndoReport,
    },
    /// Tasks a crash cut off.
    UndoRecover {
        tasks: Vec<Receipt>,
    },
    /// Whether the task waits because the screen was locked (`task.hold`).
    Hold {
        state: HoldState,
    },
    /// The confirmation is over: `answered`, `timeout`, `stopped` or `locked`.
    ConfirmClosed {
        confirm_id: String,
        approved: bool,
        reason: &'static str,
    },
    Error {
        code: String,
        message: String,
    },
    /// `task.updated`: running, done, stopped, ...
    Task {
        state: String,
        title: String,
    },
    /// Esc twice (or the OS stop): everything ends, drawings go.
    Stopped,
    /// Where the agent is about to act, in display points like `DrawOp`:
    /// `move`, `click`, `double`, `drag` or `scroll`. Sent in every mode just
    /// before the input; it never posts input itself (the UI draws a cursor).
    Pointer {
        x: f64,
        y: f64,
        action: String,
    },
}

pub type UiObserver = Box<dyn FnMut(UiEvent)>;

/// What a yes covers, shown as it is. `content` of a secret says `(hidden)`.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Exact {
    pub class: ActionClass,
    pub action: String,
    pub target: String,
    pub content: String,
    /// `action` sentence by sentence, for another language.
    pub parts: Vec<SaidPart>,
}

/// The user's answer to a `Confirm`.
#[derive(Debug, Clone, PartialEq)]
pub struct ConfirmAnswer {
    pub confirm_id: String,
    pub approved: bool,
    pub by: By,
}

/// Drains the answers given since the last call.
pub type AnswerSource = Box<dyn FnMut() -> Vec<ConfirmAnswer>>;

/// Push-to-talk audio from the app to the session: 24 kHz mono PCM16 little
/// endian chunks while the key is held, then the end of the utterance.
#[derive(Debug, Clone, PartialEq)]
pub enum AudioMsg {
    Chunk(Vec<u8>),
    End {
        /// The recording was cut (the time limit, or the microphone went
        /// away): the brain asks before it acts on the words.
        clipped: bool,
    },
}

/// Drains the audio produced since the last call.
pub type AudioSource = Box<dyn FnMut() -> Vec<AudioMsg>>;

/// The seven companion states.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum CompanionState {
    Idle,
    Listening,
    Thinking,
    Working,
    Paused,
    Error,
    Done,
}

impl CompanionState {
    /// The state after `event`, from `current`. Unknown labels change nothing.
    pub fn next(self, event: &UiEvent) -> CompanionState {
        match event {
            UiEvent::Label { label, .. } => match label.to_ascii_lowercase().as_str() {
                "listening" => CompanionState::Listening,
                "thinking" => CompanionState::Thinking,
                "working" => CompanionState::Working,
                "paused" => CompanionState::Paused,
                _ => self,
            },
            UiEvent::Error { .. } => CompanionState::Error,
            UiEvent::Task { state, .. } => match state.as_str() {
                "done" => CompanionState::Done,
                "running" | "started" => CompanionState::Working,
                "stopped" => CompanionState::Paused,
                "error" | "failed" | "timeout" => CompanionState::Error,
                _ => self,
            },
            UiEvent::Stopped => CompanionState::Paused,
            UiEvent::Hold {
                state: HoldState::Paused | HoldState::Locked,
            } => CompanionState::Paused,
            _ => self,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn label(l: &str) -> UiEvent {
        UiEvent::Label {
            label: l.into(),
            detail: None,
        }
    }

    #[test]
    fn labels_and_task_states_drive_the_companion() {
        let mut s = CompanionState::Idle;
        for (e, want) in [
            (label("Thinking"), CompanionState::Thinking),
            (label("Working"), CompanionState::Working),
            (label("Something new"), CompanionState::Working),
            (label("Paused"), CompanionState::Paused),
            (label("Listening"), CompanionState::Listening),
            (
                UiEvent::Error {
                    code: "x".into(),
                    message: "y".into(),
                },
                CompanionState::Error,
            ),
            (
                UiEvent::Task {
                    state: "done".into(),
                    title: "t".into(),
                },
                CompanionState::Done,
            ),
            (UiEvent::Stopped, CompanionState::Paused),
        ] {
            s = s.next(&e);
            assert_eq!(s, want);
        }
    }

    #[test]
    fn events_serialise_with_a_kind() {
        let j = serde_json::to_value(UiEvent::Draw {
            op: DrawOp::Circle {
                x: 1.0,
                y: 2.0,
                r: 3.0,
                label: None,
            },
        })
        .unwrap();
        assert_eq!(j["kind"], "draw");
        assert_eq!(j["op"]["shape"], "circle");
    }
}
