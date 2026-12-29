//! The companion overlay's model: what the overlay window and the confirm pill
//! draw, reduced from the session's [`UiEvent`]s. Pure data, so it is tested
//! without a window; the shell sends each new snapshot to the webviews.

use openpa_client_core::ui::{CompanionState, DrawOp, Exact, UiEvent};
use serde::Serialize;

const MAX_DRAWINGS: usize = 50;

#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Drawing {
    pub id: u64,
    #[serde(flatten)]
    pub op: DrawOp,
}

#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct ConfirmView {
    pub confirm_id: String,
    pub summary: String,
    pub countdown_s: f64,
    /// The exact action, target and content (None: only the summary).
    pub exact: Option<Exact>,
}

/// Where the agent last acted, for the overlay's cursor. `seq` grows with
/// every action, so a second click on the same spot still shows.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct PointerView {
    pub x: f64,
    pub y: f64,
    pub action: String,
    pub seq: u64,
}

/// "Undo that?" beside the pointer, for words that only sounded like an undo.
/// It answers nothing by itself and takes no key.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct QuestionView {
    /// What the words probably meant ("undo that").
    pub text: String,
    /// The undo shortcut, when it works.
    pub keys: Option<String>,
    /// The pointer's place on the overlay's display, 0 to 1 each way.
    pub at: Option<[f64; 2]>,
}

/// How long the question stays (`questionStays` in the Mac app).
pub const QUESTION_STAYS: std::time::Duration = std::time::Duration::from_secs(8);

#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct OverlayModel {
    pub state: CompanionState,
    /// What the agent last said (the companion's bubble).
    pub say: Option<String>,
    pub drawings: Vec<Drawing>,
    pub confirm: Option<ConfirmView>,
    pub error: Option<String>,
    pub pointer: Option<PointerView>,
    pub question: Option<QuestionView>,
    pub display: Option<[f64; 4]>,
    /// Counts every change, so the UI can tell a new `Done` from the last one.
    pub rev: u64,
    next_id: u64,
}

impl Default for OverlayModel {
    fn default() -> Self {
        OverlayModel {
            state: CompanionState::Idle,
            say: None,
            drawings: Vec::new(),
            confirm: None,
            error: None,
            pointer: None,
            question: None,
            display: None,
            rev: 0,
            next_id: 1,
        }
    }
}

impl OverlayModel {
    /// A new task: the last one's drawings, bubble and error go.
    pub fn begin_task(&mut self) {
        let rev = self.rev + 1;
        *self = OverlayModel {
            state: CompanionState::Thinking,
            rev,
            ..Default::default()
        };
    }

    /// The task ended outside the brain's own events (failed, or stopped by Stop).
    pub fn end_task(&mut self, state: CompanionState, error: Option<String>) {
        self.state = state;
        self.confirm = None;
        if state != CompanionState::Done {
            self.pointer = None;
            self.drawings.clear();
        }
        if error.is_some() {
            self.error = error;
        }
        self.rev += 1;
    }

    pub fn apply(&mut self, e: &UiEvent) {
        self.rev += 1;
        let next = self.state.next(e);
        match e {
            UiEvent::Display { bounds } => self.display = Some(*bounds),
            UiEvent::Draw { op: DrawOp::Clear } => self.drawings.clear(),
            UiEvent::Draw { op } => {
                if self.drawings.len() >= MAX_DRAWINGS {
                    self.drawings.remove(0);
                }
                self.drawings.push(Drawing {
                    id: self.next_id,
                    op: op.clone(),
                });
                self.next_id += 1;
            }
            UiEvent::Say { text, .. } => self.say = Some(text.clone()),
            UiEvent::Error { message, .. } => self.error = Some(message.clone()),
            UiEvent::Confirm {
                confirm_id,
                summary,
                countdown_s,
                exact,
            } => {
                self.confirm = Some(ConfirmView {
                    confirm_id: confirm_id.clone(),
                    summary: summary.clone(),
                    countdown_s: *countdown_s,
                    exact: exact.clone(),
                });
            }
            UiEvent::ConfirmClosed { confirm_id, .. } => {
                if self.confirm.as_ref().is_some_and(|c| &c.confirm_id == confirm_id) {
                    self.confirm = None;
                }
            }
            UiEvent::Stopped => {
                self.drawings.clear();
                self.confirm = None;
                self.pointer = None;
            }
            UiEvent::Pointer { x, y, action } => {
                let seq = self.pointer.as_ref().map_or(0, |p| p.seq) + 1;
                self.pointer = Some(PointerView {
                    x: *x,
                    y: *y,
                    action: action.clone(),
                    seq,
                });
            }
            // Kept beside this model: a receipt outlives its task (receipts.rs).
            UiEvent::Receipt { .. }
            | UiEvent::UndoReport { .. }
            | UiEvent::UndoRecover { .. }
            | UiEvent::Heard { .. }
            | UiEvent::Notice { .. }
            | UiEvent::Hold { .. }
            | UiEvent::Label { .. }
            | UiEvent::Task { .. } => {}
        }
        self.state = next;
    }
}

/// Where a card goes that asks for `height` (logical px): its height and top
/// in physical px, never outside `area` (top and height of the screen without
/// the taskbar). `up`: it grows up from `bottom`, else down from `top`. A card
/// that is higher than the screen scrolls; its title and buttons stay visible.
pub fn card_place(height: f64, scale: f64, area: (i32, u32), (top, bottom): (i32, i32), up: bool) -> (u32, i32) {
    let height = height.max(80.0) * scale;
    let height = (height as u32).min(area.1);
    let end = area.0 + area.1 as i32 - height as i32;
    let y = if up { bottom - height as i32 } else { top };
    (height, y.clamp(area.0, end.max(area.0)))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn circle() -> UiEvent {
        UiEvent::Draw {
            op: DrawOp::Circle {
                x: 1.0,
                y: 2.0,
                r: 3.0,
                label: None,
            },
        }
    }

    /// OPA-sec-56: the title and what is asked were above the screen while
    /// the yes button was still on it.
    #[test]
    fn a_card_never_starts_above_the_screen() {
        // 1920x1080 at 200 %, taskbar 96 px, the first card 60 px above the end.
        let area = (0, 984);
        for want in [80.0, 300.0, 540.0, 760.0, 4000.0, f64::NAN, f64::INFINITY] {
            for up in [true, false] {
                let (height, y) = card_place(want, 2.0, area, (560, 960), up);
                assert!(y >= 0 && y + height as i32 <= 984, "{want} {up}: {y} {height}");
            }
        }
        // It grows up from its bottom edge where there is room.
        assert_eq!(card_place(300.0, 1.0, (0, 1040), (780, 980), true), (300, 680));
        assert_eq!(card_place(300.0, 1.0, (0, 1040), (0, 200), false), (300, 0));
        // A screen above or left of the first one has negative places.
        assert_eq!(card_place(900.0, 1.0, (-800, 760), (-300, -100), true), (760, -800));
    }

    #[test]
    fn drawings_accumulate_until_clear_and_are_capped() {
        let mut m = OverlayModel::default();
        for _ in 0..3 {
            m.apply(&circle());
        }
        assert_eq!(m.drawings.len(), 3);
        assert_eq!(m.drawings.iter().map(|d| d.id).collect::<Vec<_>>(), [1, 2, 3]);
        m.apply(&UiEvent::Draw { op: DrawOp::Clear });
        assert!(m.drawings.is_empty());
        for _ in 0..(MAX_DRAWINGS + 5) {
            m.apply(&circle());
        }
        assert_eq!(m.drawings.len(), MAX_DRAWINGS);
    }

    #[test]
    fn a_confirmation_opens_and_closes_by_id() {
        let mut m = OverlayModel::default();
        m.apply(&UiEvent::Confirm {
            confirm_id: "k".into(),
            summary: "send".into(),
            countdown_s: 5.0,
            exact: None,
        });
        assert_eq!(m.confirm.as_ref().unwrap().summary, "send");
        m.apply(&UiEvent::ConfirmClosed {
            confirm_id: "other".into(),
            approved: false,
            reason: "timeout",
        });
        assert!(m.confirm.is_some(), "another id does not close it");
        m.apply(&UiEvent::ConfirmClosed {
            confirm_id: "k".into(),
            approved: true,
            reason: "answered",
        });
        assert!(m.confirm.is_none());
    }

    #[test]
    fn stop_clears_drawings_and_the_pill_and_pauses() {
        let mut m = OverlayModel::default();
        m.apply(&circle());
        m.apply(&UiEvent::Confirm {
            confirm_id: "k".into(),
            summary: "s".into(),
            countdown_s: 5.0,
            exact: None,
        });
        m.apply(&UiEvent::Stopped);
        assert_eq!(m.state, CompanionState::Paused);
        assert!(m.drawings.is_empty() && m.confirm.is_none());
    }

    #[test]
    fn a_task_runs_through_the_states() {
        let mut m = OverlayModel::default();
        m.begin_task();
        assert_eq!(m.state, CompanionState::Thinking);
        m.apply(&UiEvent::Label {
            label: "Working".into(),
            detail: None,
        });
        m.apply(&UiEvent::Say {
            text: "on it".into(),
            say: None,
        });
        assert_eq!((m.state, m.say.as_deref()), (CompanionState::Working, Some("on it")));
        m.apply(&UiEvent::Task {
            state: "done".into(),
            title: "t".into(),
        });
        assert_eq!(m.state, CompanionState::Done);
        m.begin_task();
        assert!(m.say.is_none() && m.drawings.is_empty());
        m.end_task(CompanionState::Error, Some("no brain".into()));
        assert_eq!((m.state, m.error.as_deref()), (CompanionState::Error, Some("no brain")));
    }

    #[test]
    fn done_keeps_the_drawings_so_the_user_can_look() {
        let mut m = OverlayModel::default();
        m.apply(&circle());
        m.end_task(CompanionState::Done, None);
        assert_eq!(m.drawings.len(), 1);
    }

    #[test]
    fn it_serialises_for_the_webview() {
        let mut m = OverlayModel::default();
        m.apply(&circle());
        let j = serde_json::to_value(&m).unwrap();
        assert_eq!(j["state"], "idle");
        assert_eq!(j["drawings"][0]["shape"], "circle");
        assert_eq!(j["drawings"][0]["id"], 1);
    }

    #[test]
    fn the_pointer_follows_each_action_and_goes_on_stop() {
        let mut m = OverlayModel::default();
        let act = |x: f64, action: &str| UiEvent::Pointer {
            x,
            y: 20.0,
            action: action.into(),
        };
        m.apply(&act(10.0, "click"));
        m.apply(&act(10.0, "click"));
        let p = m.pointer.clone().unwrap();
        assert_eq!((p.x, p.y, p.action.as_str(), p.seq), (10.0, 20.0, "click", 2));
        m.apply(&UiEvent::Stopped);
        assert!(m.pointer.is_none());
        m.apply(&act(5.0, "move"));
        m.begin_task();
        assert!(m.pointer.is_none(), "a new task starts without the old pointer");
    }
}
