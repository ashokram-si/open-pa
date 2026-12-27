//! The Windows cases of `tests/test_gate_windows_upstream.py` through the Rust gate.

use openpa_gate::deny::windows_asks;
use openpa_gate::windows_deny_text;
use serde_json::Value;

fn texts(v: &Value) -> Vec<&str> {
    match v {
        Value::Array(a) => a.iter().map(|t| t.as_str().unwrap()).collect(),
        Value::Object(o) => o.values().flat_map(texts).collect(),
        _ => panic!("bad fixture"),
    }
}

#[test]
fn the_upstream_windows_cases_get_the_python_gates_answers() {
    let cases: Value = serde_json::from_str(include_str!("fixtures/windows_upstream.json")).unwrap();
    for t in texts(&cases["deny"]) {
        assert!(windows_deny_text(t), "{t}");
    }
    for t in texts(&cases["ask"]) {
        assert!(windows_asks(t) || windows_deny_text(t), "{t}");
    }
    for t in texts(&cases["allow"]) {
        assert!(!windows_deny_text(t) && !windows_asks(t), "{t}");
    }
}
