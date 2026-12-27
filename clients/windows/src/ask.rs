//! `openpa-windows --ask`, what the Start menu entry runs: start the bundled
//! brain once, then ask for tasks and run each one with the same brain. The
//! client gives that brain its owner token on stdin (`brain.rs`), so no
//! script holds the token in an environment other programs of this user can
//! read (freefall 2275).

use openpa_client_core::runner::Args;

use crate::brain::Ensured;

const PROMPT: &str = "What should Open PA do? ";
pub const READY: &str = "Connected to the Open PA brain. Esc twice stops a task.\n\
     Close this window to stop Open PA and the brain it started.\n";
const NO_BRAIN: &str = "Open PA cannot start its brain: its files are missing. Reinstall Open PA to put them back.";

/// The arguments after `--ask`, or None when it was not given.
pub fn args(args: &[String]) -> Option<Result<Vec<String>, String>> {
    let rest: Vec<String> = args.iter().filter(|a| *a != "--ask").cloned().collect();
    if rest.len() == args.len() {
        return None;
    }
    if let Some(flag) = rest.iter().find(|a| *a == "--text" || *a == "--fake") {
        return Some(Err(format!("--ask asks for each task itself: leave out {flag}")));
    }
    Some(Ok(rest))
}

/// Ask until `next` has no more lines. `start` finds or starts the brain;
/// `run` is one run on it, without a text the connection check. An error of
/// the check ends it; an error of a task is told and the next one is asked.
pub fn run(
    a: &Args,
    mut start: impl FnMut() -> Result<Ensured, String>,
    mut next: impl FnMut(&str) -> Option<String>,
    mut run: impl FnMut(&Args, Option<String>) -> Result<(), String>,
    mut say: impl FnMut(&str),
) -> Result<(), String> {
    let mut brain = start()?;
    let with = |brain: &Ensured, text: Option<String>| Args {
        brain: brain.url.clone(),
        text,
        ..a.clone()
    };
    run(&with(&brain, None), brain.owner_token.clone()).map_err(|e| {
        if e.starts_with("cannot reach the brain:") {
            NO_BRAIN.into()
        } else {
            e
        }
    })?;
    say(READY);
    while let Some(line) = next(PROMPT) {
        let task = line.trim();
        if task.trim_matches(['"', ' ']).is_empty() {
            continue;
        }
        // Someone else's brain is looked for again before each task; ours
        // only when it has stopped.
        let stopped = brain.started.as_mut().map(|b| b.exited());
        if let Some(Some(why)) = &stopped {
            say(why);
        }
        if stopped.is_none_or(|why| why.is_some()) {
            match start() {
                Ok(b) => brain = b,
                Err(e) => {
                    say(&format!("error: {e}"));
                    continue;
                }
            }
        }
        if let Err(e) = run(&with(&brain, Some(task.into())), brain.owner_token.clone()) {
            say(&format!("error: {e}"));
        }
        say("");
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use openpa_client_core::runner::parse_args;
    use std::cell::RefCell;

    type Seen = Vec<(String, Option<String>, Option<String>)>;

    fn session(
        lines: &[&str],
        tokens: &[Option<&str>],
        mut fail: impl FnMut(&Args) -> Option<String>,
    ) -> (Result<(), String>, Seen, String) {
        let mut lines = lines.iter();
        let mut n = 0;
        let seen = RefCell::new(Vec::new());
        let mut said = String::new();
        let result = run(
            &parse_args(&[]).unwrap(),
            || {
                let token = tokens[n.min(tokens.len() - 1)].map(String::from);
                n += 1;
                Ok(Ensured {
                    started: None,
                    url: format!("ws://127.0.0.1:{}/v1/session", 8765 + n),
                    owner_token: token,
                })
            },
            |_| lines.next().map(|l| l.to_string()),
            |a, token| {
                seen.borrow_mut().push((a.brain.clone(), a.text.clone(), token));
                fail(a).map_or(Ok(()), Err)
            },
            |line| said.push_str(line),
        );
        (result, seen.into_inner(), said)
    }

    #[test]
    fn every_task_runs_with_the_token_its_brain_was_given() {
        let (result, seen, said) = session(
            &["", "  open Notepad & say \"hi\"\r\n"],
            &[Some("a"), Some("b")],
            |_| None,
        );
        assert_eq!(result, Ok(()));
        let url = |n: u16| format!("ws://127.0.0.1:{n}/v1/session");
        assert_eq!(
            seen,
            [
                (url(8766), None, Some("a".into())),
                (url(8767), Some("open Notepad & say \"hi\"".into()), Some("b".into())),
            ]
        );
        assert!(said.starts_with(READY));
    }

    /// freefall 1061 and 1292: cmd.exe turned `open C:\` into `open C:"`, cut a
    /// long line in two tasks, and sent a line of only quotes or spaces.
    #[test]
    fn a_line_is_one_task_exactly_as_typed() {
        let long = format!("open C:\\ {}", "x".repeat(1200));
        let (_, seen, _) = session(&["open C:\\\r\n", &long, "\"\"\n", "  \n"], &[None], |_| None);
        let texts: Vec<_> = seen.into_iter().filter_map(|(_, text, _)| text).collect();
        assert_eq!(texts, ["open C:\\".to_string(), long]);
    }

    #[test]
    fn a_brain_that_refuses_the_check_ends_it_and_a_failed_task_does_not() {
        let (result, seen, said) = session(&["x"], &[None], |_| Some("another Open PA is running".into()));
        assert_eq!(result, Err("another Open PA is running".into()));
        assert!(seen.len() == 1 && !said.contains("Connected"));
        let refused = |_: &Args| Some("cannot reach the brain: refused".into());
        assert_eq!(session(&["x"], &[None], refused).0, Err(NO_BRAIN.into()));
        let (result, seen, said) = session(&["x", "y"], &[None], |a| a.text.as_ref().map(|t| format!("no {t}")));
        assert_eq!((result, seen.len()), (Ok(()), 3));
        assert!(said.contains("error: no x") && said.contains("error: no y"));
    }

    #[test]
    fn ask_takes_no_task_and_no_fake_desktop() {
        let v = |a: &[&str]| args(&a.iter().map(|s| s.to_string()).collect::<Vec<_>>());
        assert_eq!(v(&["--text", "x"]), None);
        assert_eq!(
            v(&["--ask", "--seconds", "9"]),
            Some(Ok(vec!["--seconds".into(), "9".into()]))
        );
        assert!(v(&["--ask", "--text", "x"]).unwrap().is_err() && v(&["--fake", "--ask"]).unwrap().is_err());
    }
}
