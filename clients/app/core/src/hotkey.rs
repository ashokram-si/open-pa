//! The talk shortcut: parsing, display and conflicts. Registration itself is in the shell
//! (Tauri's global-shortcut plugin); this part is pure and tested.

use serde::Serialize;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Shortcut {
    pub ctrl: bool,
    pub alt: bool,
    pub shift: bool,
    pub meta: bool,
    /// The one non-modifier key, lower case: `a`, `7`, `space`, `f5`.
    pub key: String,
}

const NAMED_KEYS: &[&str] = &[
    "space",
    "enter",
    "tab",
    "backspace",
    "up",
    "down",
    "left",
    "right",
    "home",
    "end",
    "pageup",
    "pagedown",
    "insert",
    "delete",
    "comma",
    "period",
    "slash",
    "semicolon",
    "quote",
    "minus",
    "equal",
];

/// Combinations that would break the desktop or common editing.
const RESERVED: &[&str] = &[
    "ctrl+c",
    "ctrl+v",
    "ctrl+x",
    "ctrl+z",
    "ctrl+a",
    "ctrl+s",
    "ctrl+w",
    "ctrl+q",
    "alt+f4",
    "alt+tab",
    "ctrl+alt+delete",
    "ctrl+shift+escape",
    "meta+l",
    "meta+d",
];

impl Shortcut {
    /// "ctrl+space", "Ctrl+Shift+Space", "cmd+k" (cmd is meta). Needs at least
    /// one modifier and exactly one key.
    pub fn parse(text: &str) -> Option<Shortcut> {
        let mut s = Shortcut {
            ctrl: false,
            alt: false,
            shift: false,
            meta: false,
            key: String::new(),
        };
        for part in text.split('+').map(|p| p.trim().to_ascii_lowercase()) {
            match part.as_str() {
                "ctrl" | "control" => s.ctrl = true,
                "alt" | "option" => s.alt = true,
                "shift" => s.shift = true,
                "meta" | "super" | "cmd" | "win" => s.meta = true,
                k if s.key.is_empty() && valid_key(k) => s.key = k.to_string(),
                _ => return None,
            }
        }
        (!s.key.is_empty() && (s.ctrl || s.alt || s.shift || s.meta)).then_some(s)
    }

    /// The canonical text stored in settings.
    pub fn text(&self) -> String {
        let mut parts = Vec::new();
        for (on, name) in [
            (self.ctrl, "ctrl"),
            (self.alt, "alt"),
            (self.shift, "shift"),
            (self.meta, "meta"),
        ] {
            if on {
                parts.push(name.to_string());
            }
        }
        parts.push(self.key.clone());
        parts.join("+")
    }

    /// The form the global-shortcut plugin parses: `Ctrl+Shift+Space`.
    pub fn accelerator(&self) -> String {
        let cap = |k: &str| {
            let mut c = k.chars();
            c.next()
                .map(|f| f.to_ascii_uppercase().to_string() + c.as_str())
                .unwrap_or_default()
        };
        let mut parts = Vec::new();
        for (on, name) in [
            (self.ctrl, "Ctrl"),
            (self.alt, "Alt"),
            (self.shift, "Shift"),
            (self.meta, "Super"),
        ] {
            if on {
                parts.push(name.to_string());
            }
        }
        parts.push(match self.key.as_str() {
            k if k.len() == 1 && k.chars().all(|c| c.is_ascii_digit()) => k.to_string(),
            k if k.len() == 1 => k.to_ascii_uppercase(),
            k => cap(k),
        });
        parts.join("+")
    }

    /// Why this shortcut should not be used, if it should not.
    pub fn conflict(&self) -> Option<&'static str> {
        let me = self.text();
        // `text` orders modifiers ctrl, alt, shift, meta; the reserved list uses the same order.
        RESERVED
            .contains(&me.as_str())
            .then_some("This shortcut is used by the system or by common editing.")
    }
}

fn valid_key(k: &str) -> bool {
    NAMED_KEYS.contains(&k)
        || (k.len() == 1 && k.chars().all(|c| c.is_ascii_lowercase() || c.is_ascii_digit()))
        || (k.starts_with('f') && k[1..].parse::<u8>().is_ok_and(|n| (1..=12).contains(&n)))
}

/// The default talk shortcut.
pub const DEFAULT_TALK: &str = "ctrl+space";

/// The default undo shortcut. Four keys, so nobody presses it by accident, and
/// no letter: with one, Ctrl+Alt is AltGr, which types (Shift+AltGr+Z is Ż on
/// a Polish keyboard). Win shortcuts belong to Windows.
pub const DEFAULT_UNDO: &str = "ctrl+alt+shift+backspace";

/// Why this can't be the undo shortcut (`talk`: the other one), if it can't.
/// Empty is off.
pub fn undo_problem(text: &str, talk: &str) -> Option<&'static str> {
    if text.is_empty() {
        return None;
    }
    let Some(s) = Shortcut::parse(text) else {
        return Some("unknown undo shortcut");
    };
    if Shortcut::parse(talk).is_some_and(|t| t == s) {
        return Some("The talk shortcut is the same. Choose another.");
    }
    if !(s.ctrl || s.alt || s.meta) {
        return Some("Use Ctrl or Alt with it: Shift alone is typing.");
    }
    s.conflict()
}

/// Is the shortcut registered with the OS?
#[derive(Debug, Clone, PartialEq, Serialize)]
#[serde(tag = "state", rename_all = "kebab-case")]
pub enum HotkeySupport {
    Global,
    /// Turned off.
    Off,
    /// Registering failed (another program owns it, or the OS refused).
    Failed {
        detail: String,
    },
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parsing_and_canonical_text() {
        let s = Shortcut::parse("Ctrl + Shift+Space").unwrap();
        assert_eq!(s.text(), "ctrl+shift+space");
        assert_eq!(s.accelerator(), "Ctrl+Shift+Space");
        assert_eq!(Shortcut::parse("alt+f5").unwrap().accelerator(), "Alt+F5");
        assert_eq!(Shortcut::parse("cmd+k").unwrap().accelerator(), "Super+K");
        assert_eq!(Shortcut::parse("ctrl+7").unwrap().accelerator(), "Ctrl+7");
    }

    #[test]
    fn bad_shortcuts_are_refused() {
        for bad in [
            "",
            "space",
            "ctrl",
            "ctrl+",
            "ctrl+a+b",
            "ctrl+banana",
            "ctrl+f13",
            "ctrl+--x",
            "ctrl+space;rm",
        ] {
            assert!(Shortcut::parse(bad).is_none(), "{bad}");
        }
    }

    #[test]
    fn system_shortcuts_are_flagged() {
        assert!(Shortcut::parse("ctrl+c").unwrap().conflict().is_some());
        assert!(Shortcut::parse("alt+f4").unwrap().conflict().is_some());
        assert!(Shortcut::parse("ctrl+space").unwrap().conflict().is_none());
    }

    #[test]
    fn the_default_is_usable() {
        assert_eq!(Shortcut::parse(DEFAULT_TALK).unwrap().conflict(), None);
        assert_eq!(undo_problem(DEFAULT_UNDO, DEFAULT_TALK), None);
        assert_eq!(Shortcut::parse(DEFAULT_UNDO).unwrap().text(), DEFAULT_UNDO);
        assert_eq!(
            Shortcut::parse(DEFAULT_UNDO).unwrap().accelerator(),
            "Ctrl+Alt+Shift+Backspace"
        );
    }

    #[test]
    fn the_undo_shortcut_can_be_off_but_never_a_key_people_type() {
        assert_eq!(undo_problem("", DEFAULT_TALK), None);
        for bad in [
            "ctrl+z",
            "shift+a",
            "shift+enter",
            "enter",
            "ctrl+space",
            "Ctrl + Space",
            "banana",
        ] {
            assert!(undo_problem(bad, DEFAULT_TALK).is_some(), "{bad}");
        }
    }
}
