//! The cases of `tests/test_gate_more_shell.py` through the Rust gate.

use openpa_gate::{Action, Platform, Rules};
use serde_json::Value;

#[test]
fn hidden_shell_text_gets_the_python_gates_answers() {
    let cases: Value = serde_json::from_str(include_str!("fixtures/more_shell.json")).unwrap();
    let mut bad = Vec::new();
    let mut n = 0;
    for case in cases.as_object().unwrap().values().flat_map(|c| c.as_array().unwrap()) {
        let [platform, want, text] = [0, 1, 2].map(|i| case[i].as_str().unwrap());
        let platform = match platform {
            "windows" => Platform::Windows,
            _ => Platform::Macos,
        };
        let got = match Rules::new(platform).text_rules(text).map(|v| v.action) {
            Some(Action::Deny) => "deny",
            Some(Action::Confirm) => "ask",
            _ => "run",
        };
        n += 1;
        if got != want {
            bad.push(format!("{text}: {got}, not {want}"));
        }
    }
    assert!(n > 130 && bad.is_empty(), "{}", bad.join("\n"));
}
