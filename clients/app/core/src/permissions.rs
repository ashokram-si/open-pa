//! What this OS needs before Open PA can see and act, as rows the onboarding
//! page shows.
//!
//! - Windows: nothing has to be granted for the screen, the accessibility tree
//!   or input; the microphone is allowed in Windows Settings (the first use
//!   asks). The one limit to know: Windows hides input to elevated windows, so
//!   Esc twice may not reach Open PA while an administrator window has focus.

use serde::Serialize;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum State {
    /// In order.
    Ok,
    /// Missing: the page says what to do.
    Missing,
    /// Cannot be checked from here; read the note.
    Unknown,
    /// Nothing to do, a limit worth knowing.
    Info,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Row {
    /// Stable id; the UI has Dutch and English text for `perm.<id>.title` and `perm.<id>.<state>`.
    pub id: &'static str,
    pub state: State,
}

pub fn check_windows(mic_known: Option<bool>) -> Vec<Row> {
    vec![
        Row {
            id: "screen",
            state: State::Info,
        },
        Row {
            id: "microphone",
            state: match mic_known {
                Some(true) => State::Ok,
                Some(false) => State::Missing,
                None => State::Unknown,
            },
        },
        Row {
            id: "elevated",
            state: State::Info,
        },
    ]
}

/// Every row that must be right is right (Info and Unknown never block).
pub fn all_ok(rows: &[Row]) -> bool {
    rows.iter().all(|r| !matches!(r.state, State::Missing))
}

/// The rows for this machine.
pub fn check_now() -> Vec<Row> {
    #[cfg(windows)]
    {
        check_windows(None)
    }
    #[cfg(not(windows))]
    {
        Vec::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn windows_has_nothing_to_grant_but_says_the_elevated_limit() {
        let rows = check_windows(None);
        assert!(all_ok(&rows));
        assert!(rows.iter().any(|r| r.id == "elevated" && r.state == State::Info));
        assert!(!all_ok(&check_windows(Some(false))));
    }
}
