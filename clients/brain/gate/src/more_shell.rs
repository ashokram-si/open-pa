//! Shell text the patterns in `deny.rs` miss. Port of
//! `openpa/safety/more_shell.py`: write a hidden command the plain way
//! (`$x = Remove-Item`, `rm$@ -rf`), then match the commands those patterns do
//! not name. It only ever adds a deny or an ask. The patterns are Python's own
//! (`pypatterns.rs`); an engine error denies or asks.
//!
//! Freefall issues 3083 to 3105, 3205, 3206 and 2738, and Freefall PRs 1854,
//! 1859 and 1863; see THIRD_PARTY_NOTICES.md.

use std::sync::OnceLock;

use fancy_regex::{Captures, Error, Regex as Fancy, RegexBuilder};
use openpa_pycompat::pattern::{Flags, translate};

use crate::deny::BACKTRACK_LIMIT;
use crate::pypatterns as py;

/// Python `ASK_REASON`.
pub const ASK_REASON: &str = "changes services, permissions or a file's whole content";

struct Patterns {
    fetch: Fancy,
    empty: Fancy,
    quoted_paren: Fancy,
    inner_substitution: Fancy,
    other_fetch: Fancy,
    other_shell: Fancy,
    interpreter: Fancy,
    value_options: [Fancy; 5],
    flag: Fancy,
    unix_deny: Fancy,
    windows_deny: Fancy,
    windows_ask: Fancy,
    ps_concat: Fancy,
    ps_get_command: Fancy,
    ps_assign: Fancy,
    ps_calls_name: Fancy,
    cmd_for: Fancy,
    cmd_if: Fancy,
    quoted_exe: Fancy,
    double_dash: Fancy,
}

fn patterns() -> &'static Patterns {
    static P: OnceLock<Patterns> = OnceLock::new();
    P.get_or_init(|| {
        // The flags of each pattern are named in pypatterns.rs.
        let plain = Flags::default();
        let i = Flags {
            ignore_case: true,
            ..plain
        };
        let im = Flags { multiline: true, ..i };
        let ia = Flags { ascii: true, ..i };
        let ima = Flags { ascii: true, ..im };
        let build = |lead: &str, pattern: &str, flags| {
            RegexBuilder::new(&format!("{lead}{}", translate(pattern, flags)))
                .backtrack_limit(BACKTRACK_LIMIT)
                .build()
                .expect("more_shell pattern compiles")
        };
        let re = |pattern: &str, flags| build("", pattern, flags);
        // Python's `pattern.match(text, at)`: only at the place given.
        let at = |pattern: &str| build(r"\G", pattern, ia);
        Patterns {
            fetch: re(py::MORE_FETCH, i),
            empty: re(py::MORE_EMPTY, plain),
            quoted_paren: re(py::MORE_QUOTED_PAREN, plain),
            inner_substitution: re(py::MORE_INNER_SUBSTITUTION, plain),
            other_fetch: re(py::MORE_OTHER_FETCH, ia),
            other_shell: re(py::MORE_OTHER_SHELL, ima),
            interpreter: re(py::MORE_INTERPRETER, ia),
            value_options: [
                at(py::MORE_VALUE_OPTIONS_0),
                at(py::MORE_VALUE_OPTIONS_1),
                at(py::MORE_VALUE_OPTIONS_2),
                at(py::MORE_VALUE_OPTIONS_3),
                at(py::MORE_VALUE_OPTIONS_4),
            ],
            flag: at(py::MORE_FLAG),
            unix_deny: re(py::MORE_UNIX_DENY, im),
            windows_deny: re(py::MORE_WINDOWS_DENY, im),
            windows_ask: re(py::MORE_WINDOWS_ASK, im),
            ps_concat: re(py::MORE_PS_CONCAT, plain),
            ps_get_command: re(py::MORE_PS_GET_COMMAND, i),
            ps_assign: re(py::MORE_PS_ASSIGN, plain),
            ps_calls_name: re(py::MORE_PS_CALLS_NAME, plain),
            cmd_for: re(py::MORE_CMD_FOR, i),
            cmd_if: re(py::MORE_CMD_IF, i),
            quoted_exe: re(py::MORE_QUOTED_EXE, plain),
            double_dash: re(py::MORE_DOUBLE_DASH, i),
        }
    })
}

/// Python's `pattern.sub`.
fn sub(re: &Fancy, text: &str, with: impl Fn(&Captures<'_, str>) -> String) -> Result<String, Error> {
    let (mut out, mut last) = (String::with_capacity(text.len()), 0);
    for caps in re.captures_iter(text) {
        let caps = caps?;
        let whole = caps.get(0).expect("group 0");
        out.push_str(&text[last..whole.start()]);
        out.push_str(&with(&caps));
        last = whole.end();
    }
    out.push_str(&text[last..]);
    Ok(out)
}

fn put(re: &Fancy, text: &str, with: &str) -> Result<String, Error> {
    sub(re, text, |_| with.to_string())
}

/// Python `_bare_interpreters`: each interpreter without its valued options,
/// so what comes next (nothing, `-`, or a script file) is seen.
fn bare_interpreters(text: &str) -> Result<String, Error> {
    let p = patterns();
    let (mut out, mut at) = (String::with_capacity(text.len()), 0);
    for caps in p.interpreter.captures_iter(text) {
        let caps = caps?;
        let whole = caps.get(0).expect("group 0");
        if whole.start() < at {
            continue;
        }
        let kind = (1..=5).find(|&n| caps.get(n).is_some()).expect("one of the groups");
        out.push_str(&text[at..whole.start()]);
        let name = whole.as_str().to_lowercase();
        out.push_str(match kind {
            1 => "python3",
            _ => name.strip_suffix(".exe").unwrap_or(&name),
        });
        at = whole.end();
        loop {
            if let Some(valued) = p.value_options[kind - 1].find_from_pos(text, at)? {
                at = valued.end();
            } else if let Some(flag) = p.flag.find_from_pos(text, at)? {
                out.push_str(flag.as_str());
                at = flag.end();
            } else {
                break;
            }
        }
    }
    out.push_str(&text[at..]);
    Ok(out)
}

/// Python `plain_unix`: without what expands to nothing.
pub fn plain_unix(text: &str) -> Result<String, Error> {
    let p = patterns();
    let mut out = put(&p.quoted_paren, &put(&p.empty, text, "")?, "")?;
    let fetched = put(&p.other_fetch, &out, "curl")?;
    if p.fetch.is_match(&fetched)? {
        let shells = sub(&p.other_shell, &fetched, |c| {
            format!("{}sh", c.get(1).map_or("", |m| m.as_str()))
        })?;
        out = bare_interpreters(&shells)?;
    }
    for _ in 0..4 {
        let new = sub(&p.inner_substitution, &out, |c| {
            let inner = c.get(0).map_or("", |m| m.as_str());
            // An engine error keeps the text, so nothing is hidden.
            match p.fetch.is_match(inner) {
                Ok(false) => String::new(),
                _ => inner.to_string(),
            }
        })?;
        if new == out {
            break;
        }
        out = new;
    }
    Ok(out)
}

/// Python `plain_windows`: each command where the deny patterns look for one.
pub fn plain_windows(text: &str) -> Result<String, Error> {
    let p = patterns();
    let calls = p.ps_calls_name.is_match(text)?;
    let group = |c: &Captures<'_, str>| c.get(1).map_or("", |m| m.as_str()).to_string();
    let out = if calls {
        put(&p.ps_concat, text, "")?
    } else {
        text.to_string()
    };
    let out = sub(&p.ps_get_command, &out, |c| format!("; {}", group(c)))?;
    let out = sub(&p.quoted_exe, &out, group)?;
    let out = sub(&p.ps_assign, &out, |c| {
        let m = c.get(0).expect("group 0");
        if calls || !out[m.end()..].starts_with(['\'', '"']) {
            "; ".to_string()
        } else {
            m.as_str().to_string()
        }
    })?;
    let out = put(&p.cmd_for, &out, "; ")?;
    let out = put(&p.cmd_if, &out, "; ")?;
    put(&p.double_dash, &out, "-")
}

pub fn unix_denies(plain: &str) -> Result<bool, Error> {
    patterns().unix_deny.is_match(plain)
}

pub fn windows_denies(text: &str) -> Result<bool, Error> {
    patterns().windows_deny.is_match(text)
}

/// Python `windows_asks(plain_windows(text))`. An engine error asks.
pub fn windows_asks(text: &str) -> bool {
    plain_windows(text)
        .and_then(|bare| patterns().windows_ask.is_match(&bare))
        .unwrap_or(true)
}
