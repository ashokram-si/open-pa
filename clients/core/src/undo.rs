//! Undo on the client: read the old value before an action and the new one
//! after it, and put the old one back when the user asks. The brain keeps the
//! journal and decides; this only reads and writes named controls.
//!
//! The rules, the same as on the Mac (`UndoReader.swift`):
//! - Capture changes nothing, and refuses with a reason whenever it can't be
//!   sure: what can't be restored exactly is "not undoable", never a guess.
//! - A password field gives its role and nothing else: no value, no length,
//!   no label.
//! - Before a restore the control must match every part of the target and
//!   still hold the value the action left. After it, the value is read back;
//!   "undone" is said only when the old value is really there.
//!
//! The logic is generic over [`Desk`] (UI Automation on Windows, a small fake
//! in the tests), so all of it runs on any OS.

use std::collections::VecDeque;
use std::time::{Duration, Instant};

use crate::privacy::TargetBinding;
use crate::protocol::AxElement;
use crate::protocol::undo::{
    Happened, RestoreKind, Restored, UndoFacts, UndoOutcome, UndoPrepared, UndoRestore, UndoRestored, UndoTarget,
    UndoValue,
};

/// What a control is, as far as undo cares.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Class {
    /// Takes text: a field, or a combo box one can type in.
    Text,
    /// A combo box whose value is one of its items.
    Combo,
    Toggle,
    /// One of a group where one is on: a radio button or a tab.
    Choice,
    /// An item of a list.
    Item,
    /// Has a press of its own that undo can't take back.
    Press,
    /// A web page or a whole document.
    Page,
    #[default]
    Other,
}

/// What a control says about itself, without its value. For a password field
/// only `role` and `secure` are filled in: its names are never asked for.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct Info {
    pub role: String,
    pub class: Class,
    pub name: String,
    pub identifier: String,
    pub secure: bool,
    pub enabled: bool,
    pub read_only: bool,
    /// A search box or a browser's address bar, only when that is certain.
    pub search: bool,
    /// A text editor's own text, only when that is certain.
    pub editor: bool,
    /// A top-level window of its process; `name` is its title.
    pub window: bool,
}

/// Whether a text holds formatting that plain text would lose.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Style {
    Plain,
    Rich,
    Unknown,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Toggled {
    On,
    Off,
    /// Half checked: no press puts that back for sure.
    Mixed,
}

/// One control. Every read may fail (None); nothing here is guessed.
pub trait Node: Clone {
    fn info(&self) -> Option<Info>;
    /// The text of a field, or what a combo box shows.
    fn text(&self) -> Option<String>;
    fn toggled(&self) -> Option<Toggled>;
    fn selected(&self) -> Option<bool>;
    fn style(&self, text: &str) -> Style;
    fn parent(&self) -> Option<Self>;
    fn children(&self) -> Vec<Self>;
    fn same(&self, other: &Self) -> bool;
    /// These say nothing about success: the value is read back.
    fn set_text(&self, text: &str);
    fn toggle(&self);
    fn select(&self);
    fn expand(&self, open: bool);
}

/// A running app instance.
#[derive(Debug, Clone, PartialEq)]
pub struct Who {
    pub binding: TargetBinding,
    /// Seconds since 1970.
    pub started: f64,
    pub app: String,
    /// What names the program itself: the exe's file name on Windows.
    pub bundle: String,
}

/// What undo asks the OS.
pub trait Desk {
    type Node: Node;
    fn who(&self, pid: u32) -> Option<Who>;
    /// The process's top-level windows.
    fn windows(&self, pid: u32) -> Vec<Self::Node>;
    /// The control of `target` that keys go to. None unless it is known.
    fn focused(&self, target: TargetBinding) -> Option<Self::Node>;
    /// The control of `target` at a global point.
    fn at(&self, target: TargetBinding, point: (f64, f64)) -> Option<Self::Node>;
    /// The live control behind a row of the element table.
    fn element(&self, target: TargetBinding, row: &AxElement) -> Option<Self::Node>;
}

/// What an action is about to touch.
#[derive(Debug, Clone)]
pub enum Subject {
    /// Keys: whatever has keyboard focus.
    Keys,
    /// Text into a named field.
    Field(AxElement),
    PressRow(AxElement),
    PressAt(f64, f64),
    Nothing,
}

/// What happened to the action itself.
#[derive(Debug, Clone, Copy)]
pub struct Did<'a> {
    pub ok: bool,
    /// Something may have reached the app.
    pub posted: bool,
    pub via: &'a str,
    /// The text the action typed.
    pub typed: Option<&'a str>,
}

/// Undo as the session uses it, without the OS types.
pub trait Undo {
    fn prepare(&mut self, id: &str, target: TargetBinding, subject: &Subject) -> UndoPrepared;
    /// Right before the action: why it may not run after all.
    fn changed(&mut self, id: &str, target: TargetBinding, subject: &Subject) -> Option<&'static str>;
    fn after(&mut self, id: &str, did: Did<'_>) -> UndoOutcome;
    /// `only`: the one app this session may touch. None: a session the user
    /// opened to undo; the target's process is then checked just as strictly.
    fn restore(
        &mut self,
        r: &UndoRestore,
        only: Option<TargetBinding>,
        stopped: &mut dyn FnMut() -> bool,
    ) -> UndoRestored;
}

const MAX_TEXT: usize = 100_000;
const MAX_DEPTH: usize = 64;
const MAX_NAME: usize = 80;
const KEEP: usize = 100;
const POLL: Duration = Duration::from_millis(20);

struct Capture<N> {
    id: String,
    /// The control that holds the value, with what it was. None: not restorable.
    held: Option<(RestoreKind, N, UndoValue)>,
    /// The control the action lands on.
    acted: Option<N>,
    /// The choice the action picks, when it picks one.
    picks: Option<String>,
    password: bool,
    /// The window it is in, for this target: another one can have its title.
    window: Option<(UndoTarget, N)>,
}

/// The captures of a session, and how long to wait for things.
pub struct Reader<N> {
    captures: VecDeque<Capture<N>>,
    /// The brain waits 300 ms for `undo.prepared`.
    pub prepare_for: Duration,
    /// How long a control gets to show its new value.
    pub settle: Duration,
    pub restore_for: Duration,
}

impl<N> Default for Reader<N> {
    fn default() -> Self {
        Reader {
            captures: VecDeque::new(),
            prepare_for: Duration::from_millis(250),
            settle: Duration::from_millis(400),
            restore_for: Duration::from_secs(1),
        }
    }
}

/// A desk with the session's captures.
pub struct Bound<'a, D: Desk> {
    pub desk: &'a D,
    pub reader: &'a mut Reader<D::Node>,
}

enum Place<N> {
    At {
        top: N,
        window: String,
        path: String,
    },
    /// Something above it is a password field.
    Secret,
    Lost,
}

/// A title as it is compared: an editor marks unsaved text with a star or a
/// dot, so the action itself changes the title of the window it types in.
fn title(t: &str) -> String {
    t.chars()
        .filter(|c| !matches!(c, '*' | '\u{25cf}' | '\u{2022}'))
        .collect::<String>()
        .trim()
        .to_string()
}

fn started(a: f64, b: f64) -> bool {
    (a - b).abs() <= 0.001
}

/// The name of a control, never its value: some name themselves after it.
fn label<N: Node>(n: &N, i: &Info) -> String {
    let name = i.name.trim();
    if name.is_empty() || (matches!(i.class, Class::Text | Class::Combo) && n.text().is_some_and(|v| v.trim() == name))
    {
        return String::new();
    }
    name.chars().take(MAX_NAME).collect()
}

/// The typed text is there. A field that formats what is typed (a phone
/// number) keeps its letters and digits in order.
fn holds(typed: &str, value: &str) -> bool {
    let lines = |s: &str| s.replace("\r\n", "\n").replace('\r', "\n").replace('\u{a0}', " ");
    let (t, v) = (lines(typed), lines(value));
    if v.contains(&t) {
        return true;
    }
    let core = |s: &str| s.chars().filter(|c| c.is_alphanumeric()).collect::<String>();
    let t = core(&t);
    !t.is_empty() && core(&v).contains(&t)
}

/// Is the new text the old one with exactly what was typed in one place, or in
/// place of one stretch? For a key (`typed` None): one stretch less, or spaces
/// and lines in one place. Anything more may be what the user typed at the same
/// moment, and putting the old text back would lose it.
fn only_ours(before: &str, typed: Option<&str>, now: &str) -> bool {
    let plain = |s: &str| {
        s.replace("\r\n", "\n")
            .replace('\r', "\n")
            .replace('\u{a0}', " ")
            .replace(['\u{201c}', '\u{201d}'], "\"")
            .replace(['\u{2018}', '\u{2019}'], "'")
            .into_bytes()
    };
    let (old, new) = (plain(before), plain(now));
    let head = old.iter().zip(&new).take_while(|(a, b)| a == b).count();
    let tail = old
        .iter()
        .rev()
        .zip(new.iter().rev())
        .take_while(|(a, b)| a == b)
        .count();
    let Some(typed) = typed else {
        let rest = tail.min(old.len() - head).min(new.len() - head);
        return new[head..new.len() - rest].iter().all(u8::is_ascii_whitespace);
    };
    let ours = plain(typed);
    let Some(kept) = new.len().checked_sub(ours.len()) else {
        return false;
    };
    kept <= old.len() && (kept.saturating_sub(tail)..=head.min(kept)).any(|at| new[at..at + ours.len()] == ours[..])
}

fn options<N: Node>(group: &N) -> Vec<(N, Info)> {
    group
        .children()
        .into_iter()
        .filter_map(|c| c.info().map(|i| (c, i)))
        .filter(|(_, i)| i.class == Class::Choice)
        .collect()
}

/// The items of a combo box, up to two levels down (a list sits between).
fn items<N: Node>(combo: &N) -> Vec<(N, Info)> {
    let mut out = Vec::new();
    for c in combo.children() {
        match c.info() {
            Some(i) if i.class == Class::Item => out.push((c, i)),
            Some(_) => out.extend(
                c.children()
                    .into_iter()
                    .filter_map(|g| g.info().map(|i| (g, i)))
                    .filter(|(_, i)| i.class == Class::Item),
            ),
            None => {}
        }
    }
    out
}

/// The one with this name; None when there is not exactly one.
fn named<N: Node>(all: Vec<(N, Info)>, name: &str) -> Option<N> {
    let mut hits = all.into_iter().filter(|(_, i)| i.name == name);
    let hit = hits.next()?.0;
    hits.next().is_none().then_some(hit)
}

/// The value now, never of a password field: a field can turn into one.
fn read<N: Node>(n: &N, kind: RestoreKind) -> Option<UndoValue> {
    let i = n.info()?;
    if i.secure {
        return None;
    }
    match kind {
        RestoreKind::Text => (i.class == Class::Text)
            .then(|| n.text())
            .flatten()
            .map(UndoValue::Text),
        RestoreKind::Toggle => match n.toggled()? {
            Toggled::On => Some(UndoValue::On(true)),
            Toggled::Off => Some(UndoValue::On(false)),
            Toggled::Mixed => None,
        },
        RestoreKind::Choice if i.class == Class::Combo => n.text().map(UndoValue::Text),
        RestoreKind::Choice => {
            let mut on = options(n).into_iter().filter(|(o, _)| o.selected() == Some(true));
            let name = on.next()?.1.name;
            on.next().is_none().then_some(UndoValue::Text(name))
        }
        RestoreKind::App => None,
    }
}

fn too_long(v: &UndoValue) -> bool {
    matches!(v, UndoValue::Text(t) if t.chars().count() > MAX_TEXT)
}

/// Where a control sits: its window's title, and the child numbers from the
/// window down.
fn place<N: Node>(n: &N, late: &dyn Fn() -> bool) -> Place<N> {
    let mut steps = Vec::new();
    let mut at = n.clone();
    for _ in 0..MAX_DEPTH {
        let Some(i) = at.info().filter(|_| !late()) else {
            return Place::Lost;
        };
        if i.secure {
            return Place::Secret;
        }
        if i.window {
            steps.reverse();
            return Place::At {
                top: at,
                window: i.name,
                path: steps.join("."),
            };
        }
        let Some(up) = at.parent() else {
            return Place::Lost;
        };
        let Some(k) = up.children().iter().position(|c| c.same(&at)) else {
            return Place::Lost;
        };
        steps.push(k.to_string());
        at = up;
    }
    Place::Lost
}

fn no(id: &str, why: &str, target: Option<UndoTarget>, facts: Option<UndoFacts>) -> Box<UndoPrepared> {
    Box::new(UndoPrepared {
        id: id.to_string(),
        restorable: false,
        reason: Some(why.to_string()),
        before: None,
        target,
        facts,
    })
}

/// For a client, or a message, that undo can do nothing with.
pub fn refused(id: &str, why: &str) -> UndoPrepared {
    *no(id, why, None, None)
}

impl<D: Desk> Bound<'_, D> {
    fn find_subject(&self, target: TargetBinding, subject: &Subject) -> Option<D::Node> {
        match subject {
            Subject::Keys => self.desk.focused(target),
            Subject::Field(row) | Subject::PressRow(row) => self.desk.element(target, row),
            Subject::PressAt(x, y) => self.desk.at(target, (*x, *y)),
            Subject::Nothing => None,
        }
    }

    /// A press lands on a control's caption or picture: the control is up to
    /// three levels above.
    fn pressable(mut n: D::Node, mut info: Info) -> (D::Node, Info) {
        for _ in 0..3 {
            if info.secure || info.class != Class::Other || info.window {
                break;
            }
            let Some((p, pi)) = n.parent().and_then(|p| p.info().map(|i| (p, i))) else {
                break;
            };
            if pi.window || pi.class == Class::Page {
                break;
            }
            (n, info) = (p, pi);
        }
        (n, info)
    }

    fn capture(
        &self,
        target: TargetBinding,
        subject: &Subject,
        cap: &mut Capture<D::Node>,
    ) -> Result<UndoPrepared, Box<UndoPrepared>> {
        let id = cap.id.clone();
        let id = id.as_str();
        let begun = Instant::now();
        let limit = self.reader.prepare_for;
        let late = move || begun.elapsed() >= limit;
        if matches!(subject, Subject::Nothing) {
            return Err(no(id, "not_supported", None, None));
        }
        let unread = || no(id, "not_read", None, None);
        let who = self
            .desk
            .who(target.pid)
            .filter(|w| w.binding == target)
            .ok_or_else(unread)?;
        let n = self.find_subject(target, subject).ok_or_else(unread)?;
        let info = n.info().ok_or_else(unread)?;
        let pressed = matches!(subject, Subject::PressRow(_) | Subject::PressAt(..));
        let (n, info) = if pressed { Self::pressable(n, info) } else { (n, info) };
        cap.acted = Some(n.clone());
        let mut to = UndoTarget {
            app: who.app.clone(),
            bundle: who.bundle.clone(),
            pid: Some(target.pid),
            started: Some(who.started),
            ..Default::default()
        };
        let role = info.role.clone();
        let secret = |to: &UndoTarget| {
            let to = UndoTarget {
                role: role.clone(),
                ..to.clone()
            };
            let facts = UndoFacts {
                role: role.clone(),
                password: true,
                ..Default::default()
            };
            no(id, "password", Some(to), Some(facts))
        };
        if info.secure {
            cap.password = true;
            return Err(secret(&to));
        }
        // Before the first name or value is taken: is it inside a password field?
        let Some(up) = n.parent() else { return Err(unread()) };
        if up.info().is_none_or(|i| i.secure) {
            cap.password = true;
            return Err(secret(&to));
        }
        let mut facts = UndoFacts {
            role: role.clone(),
            label: label(&n, &info),
            search: info.search,
            editor: info.editor,
            ..Default::default()
        };
        let (mut holder, mut hi) = (n.clone(), info.clone());
        let kind = match info.class {
            // Only puts the cursor there.
            Class::Text if pressed => return Err(no(id, "no_change", None, Some(facts))),
            Class::Text => RestoreKind::Text,
            Class::Toggle => RestoreKind::Toggle,
            Class::Combo if pressed => RestoreKind::Choice, // opens its list; the value stays
            Class::Choice | Class::Item if pressed => {
                let mut up = Some(up);
                let mut found = None;
                for _ in 0..2 {
                    let Some((p, pi)) = up.and_then(|p| p.info().map(|i| (p, i))) else {
                        break;
                    };
                    if info.class == Class::Choice || pi.class == Class::Combo {
                        found = Some((p, pi));
                        break;
                    }
                    up = p.parent();
                }
                let Some((p, pi)) = found else {
                    return Err(no(id, "not_supported", None, Some(facts)));
                };
                cap.picks = Some(info.name.clone());
                if info.class == Class::Item {
                    facts.role = pi.role.clone(); // the name stays the item's: it says what the pick does
                }
                (holder, hi) = (p, pi);
                RestoreKind::Choice
            }
            // Keys in a list of choices too: the brain would put it back as text.
            _ => return Err(no(id, "not_supported", None, Some(facts))),
        };
        let top = match place(&holder, &late) {
            Place::Secret => {
                cap.password = true;
                return Err(secret(&to));
            }
            Place::Lost => {
                let why = if late() { "timeout" } else { "not_read" };
                return Err(no(id, why, None, Some(facts)));
            }
            Place::At { top, window, path } => {
                to.window = window;
                to.path = path;
                top
            }
        };
        to.role = hi.role.clone();
        to.label = label(&holder, &hi);
        to.identifier = hi.identifier.clone();
        let refuse = |why: &str, facts: &UndoFacts| Err(no(id, why, Some(to.clone()), Some(facts.clone())));
        let Some(before) = read(&holder, kind) else {
            return refuse("not_read", &facts);
        };
        if too_long(&before) {
            return refuse("too_long", &facts);
        }
        match (kind, &before) {
            (RestoreKind::Text, UndoValue::Text(t)) => {
                facts.rich = holder.style(t) != Style::Plain;
                if facts.rich {
                    return refuse("rich_text", &facts);
                }
                if hi.read_only || !hi.enabled {
                    return refuse("read_only", &facts);
                }
            }
            // Two choices with one name can't be told apart later.
            (RestoreKind::Choice, UndoValue::Text(v))
                if v.is_empty() || (hi.class != Class::Combo && named(options(&holder), v).is_none()) =>
            {
                return refuse("not_supported", &facts);
            }
            _ => {}
        }
        if late() {
            return refuse("timeout", &facts);
        }
        cap.held = Some((kind, holder, before.clone()));
        cap.window = Some((to.clone(), top));
        Ok(UndoPrepared {
            id: id.to_string(),
            restorable: true,
            reason: None,
            before: Some(before),
            target: Some(to),
            facts: Some(facts),
        })
    }

    /// The one control that matches every part of the target. None when it
    /// is not there exactly once.
    fn find(&self, t: &UndoTarget, only: Option<TargetBinding>) -> Option<D::Node> {
        let who = self.desk.who(t.pid?)?;
        if !started(who.started, t.started?) || who.bundle != t.bundle || only.is_some_and(|b| b != who.binding) {
            return None;
        }
        let steps: Vec<usize> = match t.path.as_str() {
            "" => Vec::new(),
            p => p.split('.').map(|s| s.parse().ok()).collect::<Option<_>>()?,
        };
        if steps.len() > MAX_DEPTH {
            return None;
        }
        let at = |w: D::Node| -> Option<D::Node> {
            if title(&w.info()?.name) != title(&t.window) {
                return None;
            }
            let mut n = w;
            for k in &steps {
                if n.info()?.secure {
                    return None;
                }
                n = n.children().into_iter().nth(*k)?;
            }
            let i = n.info()?;
            (!i.secure && i.role == t.role && i.identifier == t.identifier && label(&n, &i) == t.label).then_some(n)
        };
        // The window it was in, while that is known: a new one with the same
        // title is not it. Used in two such windows: nobody knows which.
        let mut known = self
            .reader
            .captures
            .iter()
            .filter_map(|c| c.window.as_ref())
            .filter(|(to, _)| to == t);
        let first = known.next().map(|(_, w)| w);
        if first.is_some_and(|w| known.any(|(_, other)| !other.same(w))) {
            return None;
        }
        let mut found = (self.desk.windows(who.binding.pid).into_iter())
            .filter(|w| first.is_none_or(|k| k.same(w)))
            .filter_map(at);
        let one = found.next()?;
        found.next().is_none().then_some(one)
    }

    /// Picks a choice by name; false when it isn't there exactly once.
    fn pick(&self, n: &D::Node, i: &Info, name: &str, stopped: &mut dyn FnMut() -> bool) -> bool {
        if i.class != Class::Combo {
            let Some(o) = named(options(n), name).filter(|_| !stopped()) else {
                return false;
            };
            o.select();
            return true;
        }
        // Many combo boxes list their items without being opened.
        if let Some(item) = named(items(n), name) {
            if !stopped() {
                item.select();
                return true;
            }
            return false;
        }
        if stopped() {
            return false;
        }
        n.expand(true);
        let end = Instant::now() + self.reader.restore_for;
        let mut done = false;
        while !done && !stopped() {
            if let Some(item) = named(items(n), name) {
                item.select();
                done = true;
            } else if Instant::now() >= end {
                break;
            } else {
                std::thread::sleep(POLL);
            }
        }
        n.expand(false); // never leave a list open
        done
    }
}

impl<D: Desk> Undo for Bound<'_, D> {
    fn prepare(&mut self, id: &str, target: TargetBinding, subject: &Subject) -> UndoPrepared {
        let mut cap = Capture {
            id: id.to_string(),
            held: None,
            acted: None,
            picks: None,
            password: false,
            window: None,
        };
        let out = self.capture(target, subject, &mut cap).unwrap_or_else(|no| *no);
        let all = &mut self.reader.captures;
        all.retain(|c| c.id != id); // asked again after the user said yes
        all.push_back(cap);
        while all.len() > KEEP {
            all.pop_front();
        }
        out
    }

    fn changed(&mut self, id: &str, target: TargetBinding, subject: &Subject) -> Option<&'static str> {
        let c = self.reader.captures.iter().find(|c| c.id == id)?;
        if let Some(then) = &c.acted {
            // It must still land on the control the brain was told about.
            let now = self.find_subject(target, subject).and_then(|n| {
                let i = n.info()?;
                Some(match subject {
                    Subject::PressRow(_) | Subject::PressAt(..) => Self::pressable(n, i).0,
                    _ => n,
                })
            });
            if !now.is_some_and(|n| n.same(then)) {
                return Some(match subject {
                    Subject::Keys => "the keyboard focus moved",
                    _ => "the control is not the same any more",
                });
            }
        }
        let (kind, node, before) = c.held.as_ref()?;
        match read(node, *kind) {
            None => Some("the control can't be read any more"),
            Some(v) if v != *before => Some("the value changed meanwhile"),
            Some(_) => None,
        }
    }

    fn after(&mut self, id: &str, did: Did<'_>) -> UndoOutcome {
        let say = |outcome, after: Option<UndoValue>| UndoOutcome {
            id: id.to_string(),
            after: after.filter(|v| !too_long(v)),
            outcome,
            target: None,
        };
        if did.via == "dry-run" || (!did.ok && !did.posted) {
            return say(Happened::Failed, None);
        }
        // The app itself took the press or the text; events sent to a window
        // may have gone nowhere.
        let taken = did.ok && did.via.starts_with("ax-");
        let c = self.reader.captures.iter().find(|c| c.id == id);
        let Some((kind, node, before)) = c.and_then(|c| c.held.as_ref()) else {
            let secret = c.is_none_or(|c| c.password);
            let done = taken && !secret;
            return say(if done { Happened::Done } else { Happened::Unknown }, None);
        };
        let picks = c.and_then(|c| c.picks.as_deref());
        let end = Instant::now() + self.reader.settle;
        let mut last: Option<UndoValue> = None;
        loop {
            let now = read(node, *kind);
            if let Some(v) = &now {
                let steady = last.as_ref() == Some(v);
                let moved = v != before;
                let done = match (kind, v) {
                    (RestoreKind::Toggle, _) => moved,
                    (RestoreKind::Choice, UndoValue::Text(t)) => picks.map_or(!moved, |p| p == t),
                    (RestoreKind::Text, UndoValue::Text(t)) => match did.typed {
                        Some(typed) => (moved || taken) && (steady || taken) && holds(typed, t),
                        None => moved && steady,
                    },
                    _ => false,
                };
                if done {
                    // Told only when undo would take back nothing of the user's.
                    let told = match (before, v) {
                        (UndoValue::Text(old), UndoValue::Text(new)) if *kind == RestoreKind::Text => {
                            only_ours(old, did.typed, new)
                        }
                        _ => true,
                    };
                    return say(Happened::Done, now.filter(|_| told));
                }
            }
            last = now;
            if Instant::now() >= end {
                break;
            }
            std::thread::sleep(POLL);
        }
        // The action said it failed, and the value is as it was: nothing changed.
        if !did.ok && last.as_ref() == Some(before) {
            return say(Happened::Failed, last);
        }
        say(Happened::Unknown, last)
    }

    fn restore(
        &mut self,
        r: &UndoRestore,
        only: Option<TargetBinding>,
        stopped: &mut dyn FnMut() -> bool,
    ) -> UndoRestored {
        let say = |outcome, now: Option<UndoValue>| UndoRestored {
            id: r.id.clone(),
            outcome,
            now: now.filter(|v| !too_long(v)),
        };
        let kind = r.kind;
        let fits = match (&r.expect, &r.value) {
            (UndoValue::Text(_), UndoValue::Text(_)) => matches!(kind, RestoreKind::Text | RestoreKind::Choice),
            (UndoValue::On(_), UndoValue::On(_)) => kind == RestoreKind::Toggle,
            _ => false,
        };
        if !fits {
            return say(Restored::Failed, None); // also `app`: this client opens none, so it closes none
        }
        let Some(node) = self.find(&r.target, only) else {
            return say(Restored::Gone, None);
        };
        let (Some(info), Some(current)) = (node.info(), read(&node, kind)) else {
            return say(Restored::Gone, None);
        };
        if current != r.expect {
            return say(Restored::Conflict, Some(current));
        }
        if current == r.value {
            return say(Restored::Undone, Some(current)); // as it was already, or only a check
        }
        if !info.enabled {
            return say(Restored::Failed, Some(current));
        }
        if let UndoValue::Text(now) = &current
            && kind == RestoreKind::Text
        {
            if node.style(now) != Style::Plain {
                // Formatted since: plain text would throw that away.
                return say(Restored::Conflict, Some(current));
            }
            if info.read_only {
                return say(Restored::Failed, Some(current));
            }
        }
        if stopped() {
            return say(Restored::Failed, Some(current));
        }
        // Once more right before the write: the user may be changing it.
        match read(&node, kind) {
            Some(v) if v == r.expect => {}
            Some(v) => return say(Restored::Conflict, Some(v)),
            None => return say(Restored::Gone, None),
        }
        match &r.value {
            UndoValue::Text(old) if kind == RestoreKind::Text => node.set_text(old),
            UndoValue::Text(old) => {
                if !self.pick(&node, &info, old, stopped) {
                    return say(Restored::Failed, read(&node, kind));
                }
            }
            UndoValue::On(_) => {
                node.toggle();
                // A box with three states goes through the half-checked one.
                if node.toggled() == Some(Toggled::Mixed) {
                    node.toggle();
                }
            }
        }
        let end = Instant::now() + self.reader.restore_for;
        loop {
            let now = read(&node, kind);
            if now.as_ref() == Some(&r.value) {
                return say(Restored::Undone, now);
            }
            if Instant::now() >= end || stopped() {
                return say(Restored::Failed, now);
            }
            std::thread::sleep(POLL);
        }
    }
}

#[cfg(test)]
#[path = "undo_tests.rs"]
mod tests;
