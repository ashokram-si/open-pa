//! Undo against a small fake desk: controls with parents, twins, passwords,
//! three-state boxes, slow and stubborn ones.

use std::cell::RefCell;
use std::rc::Rc;

use super::*;

#[derive(Default)]
struct Ctl {
    info: Info,
    text: Option<String>,
    toggled: Option<Toggled>,
    selected: Option<bool>,
    rich: bool,
    /// Three states: off, on, half.
    three: bool,
    /// Takes the write and does not do it.
    stubborn: bool,
    /// A combo box that shows its items only while open.
    folds: bool,
    open: bool,
    parent: Option<usize>,
    kids: Vec<usize>,
    /// Every value or name read from it (a password field must stay at 0).
    reads: usize,
}

type All = Rc<RefCell<Vec<Ctl>>>;

#[derive(Clone)]
struct Fake(All, usize);

impl Fake {
    fn with<T>(&self, f: impl FnOnce(&mut Ctl) -> T) -> T {
        f(&mut self.0.borrow_mut()[self.1])
    }
}

impl Node for Fake {
    fn info(&self) -> Option<Info> {
        self.with(|c| Some(c.info.clone()))
    }
    fn text(&self) -> Option<String> {
        self.with(|c| {
            c.reads += 1;
            c.text.clone()
        })
    }
    fn toggled(&self) -> Option<Toggled> {
        self.with(|c| c.toggled)
    }
    fn selected(&self) -> Option<bool> {
        self.with(|c| c.selected)
    }
    fn style(&self, _: &str) -> Style {
        self.with(|c| if c.rich { Style::Rich } else { Style::Plain })
    }
    fn parent(&self) -> Option<Self> {
        self.with(|c| c.parent).map(|p| Fake(self.0.clone(), p))
    }
    fn children(&self) -> Vec<Self> {
        let kids = self.with(|c| if c.folds && !c.open { vec![] } else { c.kids.clone() });
        kids.into_iter().map(|k| Fake(self.0.clone(), k)).collect()
    }
    fn same(&self, other: &Self) -> bool {
        self.1 == other.1
    }
    fn set_text(&self, text: &str) {
        self.with(|c| {
            if !c.stubborn {
                c.text = Some(text.into())
            }
        })
    }
    fn toggle(&self) {
        self.with(|c| {
            if !c.stubborn {
                c.toggled = c.toggled.map(|t| match t {
                    Toggled::Off => Toggled::On,
                    Toggled::On if c.three => Toggled::Mixed,
                    _ => Toggled::Off,
                })
            }
        })
    }
    fn select(&self) {
        let (name, parent, class) = self.with(|c| (c.info.name.clone(), c.parent.unwrap(), c.info.class));
        let up = Fake(self.0.clone(), parent);
        if class == Class::Item {
            up.with(|c| c.text = Some(name));
            return;
        }
        for k in up.children() {
            k.with(|c| c.selected = Some(false));
        }
        self.with(|c| c.selected = Some(true));
    }
    fn expand(&self, open: bool) {
        self.with(|c| c.open = open)
    }
}

const ME: TargetBinding = TargetBinding { pid: 7, start_time: 70 };

struct FakeDesk {
    all: All,
    focus: RefCell<Option<usize>>,
    started: RefCell<f64>,
}

impl Desk for FakeDesk {
    type Node = Fake;
    fn who(&self, pid: u32) -> Option<Who> {
        (pid == ME.pid).then(|| Who {
            binding: ME,
            started: *self.started.borrow(),
            app: "Notes".into(),
            bundle: "notes.exe".into(),
        })
    }
    fn windows(&self, _: u32) -> Vec<Fake> {
        let tops: Vec<usize> = {
            let all = self.all.borrow();
            (0..all.len()).filter(|i| all[*i].info.window).collect()
        };
        tops.into_iter().map(|i| Fake(self.all.clone(), i)).collect()
    }
    fn focused(&self, _: TargetBinding) -> Option<Fake> {
        self.focus.borrow().map(|i| Fake(self.all.clone(), i))
    }
    fn at(&self, _: TargetBinding, p: (f64, f64)) -> Option<Fake> {
        Some(Fake(self.all.clone(), p.0 as usize)) // x is the control's number
    }
    fn element(&self, _: TargetBinding, row: &AxElement) -> Option<Fake> {
        Some(Fake(self.all.clone(), row.x as usize))
    }
}

/// A window (0) with whatever a test adds.
struct Room {
    desk: FakeDesk,
    reader: Reader<Fake>,
}

impl Room {
    fn new() -> Room {
        let window = Ctl {
            info: Info {
                role: "window".into(),
                name: "Untitled".into(),
                window: true,
                enabled: true,
                ..Default::default()
            },
            ..Default::default()
        };
        let reader = Reader {
            settle: Duration::from_millis(60),
            restore_for: Duration::from_millis(60),
            ..Default::default()
        };
        Room {
            desk: FakeDesk {
                all: Rc::new(RefCell::new(vec![window])),
                focus: RefCell::new(None),
                started: RefCell::new(1_700_000_000.5),
            },
            reader,
        }
    }
    fn add(&self, up: usize, class: Class, name: &str) -> usize {
        let mut all = self.desk.all.borrow_mut();
        let n = all.len();
        all.push(Ctl {
            info: Info {
                role: format!("{class:?}").to_lowercase(),
                class,
                name: name.into(),
                enabled: true,
                ..Default::default()
            },
            parent: Some(up),
            ..Default::default()
        });
        all[up].kids.push(n);
        n
    }
    fn field(&self, name: &str, text: &str) -> usize {
        let n = self.add(0, Class::Text, name);
        self.set(n, |c| c.text = Some(text.into()));
        n
    }
    fn set(&self, n: usize, f: impl FnOnce(&mut Ctl)) {
        f(&mut self.desk.all.borrow_mut()[n]);
    }
    fn text(&self, n: usize) -> String {
        self.desk.all.borrow()[n].text.clone().unwrap()
    }
    fn bound(&mut self) -> Bound<'_, FakeDesk> {
        Bound {
            desk: &self.desk,
            reader: &mut self.reader,
        }
    }
    fn prepare(&mut self, s: &Subject) -> UndoPrepared {
        self.bound().prepare("a", ME, s)
    }
    fn after(&mut self, via: &str, ok: bool, posted: bool, typed: Option<&str>) -> UndoOutcome {
        let did = Did { ok, posted, via, typed };
        self.bound().after("a", did)
    }
    fn restore(&mut self, target: &UndoTarget, kind: RestoreKind, expect: UndoValue, value: UndoValue) -> UndoRestored {
        let r = UndoRestore {
            id: "r".into(),
            target: target.clone(),
            kind,
            expect,
            value,
        };
        self.bound().restore(&r, None, &mut || false)
    }
}

fn row(n: usize) -> AxElement {
    AxElement {
        x: n as i64,
        ..Default::default()
    }
}
fn t(s: &str) -> UndoValue {
    UndoValue::Text(s.into())
}
use UndoValue::On;

#[test]
fn text_goes_there_and_back() {
    let mut r = Room::new();
    let f = r.field("Title", "old");
    let p = r.prepare(&Subject::Field(row(f)));
    assert!(p.restorable, "{p:?}");
    assert_eq!(p.before, Some(t("old")));
    let target = p.target.unwrap();
    assert_eq!((target.path.as_str(), target.label.as_str()), ("0", "Title"));
    assert_eq!(r.bound().changed("a", ME, &Subject::Field(row(f))), None);
    r.set(f, |c| c.text = Some("old new".into()));
    // An editor marks its title when the text changed.
    r.set(0, |c| c.info.name = "*Untitled".into());
    let a = r.after("ax-value", true, true, Some(" new"));
    assert_eq!((a.outcome, a.after), (Happened::Done, Some(t("old new"))));
    let u = r.restore(&target, RestoreKind::Text, t("old new"), t("old"));
    assert_eq!((u.outcome, u.now), (Restored::Undone, Some(t("old"))));
    assert_eq!(r.text(f), "old");
}

/// The window was closed and another one with its title opened (OPA-sec-95).
#[test]
fn a_new_window_with_the_same_name_is_not_the_old_one() {
    let mut r = Room::new();
    let f = r.add(0, Class::Toggle, "Wrap");
    r.set(f, |c| c.toggled = Some(Toggled::Off));
    let target = r.prepare(&Subject::PressRow(row(f))).target.unwrap();
    r.set(f, |c| c.toggled = Some(Toggled::On));
    let w = r.add(0, Class::Other, "Untitled");
    r.set(w, |c| {
        (c.info.window, c.parent, c.info.role) = (true, None, "window".into())
    });
    let g = r.add(w, Class::Toggle, "Wrap");
    r.set(g, |c| c.toggled = Some(Toggled::On));
    r.set(0, |c| {
        c.kids.retain(|k| *k == f);
        c.info.window = false;
    });
    let u = r.restore(&target, RestoreKind::Toggle, On(true), On(false));
    assert_eq!(u.outcome, Restored::Gone);
    assert_eq!(r.desk.all.borrow()[g].toggled, Some(Toggled::On));
    // The first one is still there next to it: that one, and only that one.
    r.set(0, |c| c.info.window = true);
    let u = r.restore(&target, RestoreKind::Toggle, On(true), On(false));
    assert_eq!(u.outcome, Restored::Undone);
    let all = r.desk.all.borrow();
    assert_eq!(
        (all[f].toggled, all[g].toggled),
        (Some(Toggled::Off), Some(Toggled::On))
    );
}

/// The user's letter lands while ours is read back (OPA-sec-88).
#[test]
fn a_letter_of_the_user_is_never_undone() {
    for now in ["Ann Leez", "zAnn Lee", "Ann Lee ", "Ann. Lee"] {
        for via in ["pid-events", "ax-value"] {
            let mut r = Room::new();
            let f = r.field("Name", "Ann");
            r.prepare(&Subject::Field(row(f)));
            r.set(f, |c| c.text = Some(now.into()));
            let a = r.after(via, true, true, Some(" Lee"));
            assert_eq!((a.outcome, a.after), (Happened::Done, None), "{now} {via}");
        }
    }
    let yes = [
        ("", Some("a"), "a"),
        ("old text", Some("new"), "new text"),
        ("aaa", Some("a"), "aaaa"),
        ("a\r\nb", Some("x\ny"), "a\nbx\ry"),
        ("été", Some("é"), "étéé"),
        ("Ann", None, "An"),
        ("  a", None, "  a\n  "),
    ];
    let no = [
        ("", Some("a"), "ab"),
        ("Ann", Some(" Lee"), "Ann Le"),
        ("", Some("0612345678"), "06-12345678"),
        ("Ann", None, "Anz"),
    ];
    assert!(yes.iter().all(|(old, typed, now)| only_ours(old, *typed, now)));
    assert!(!no.iter().any(|(old, typed, now)| only_ours(old, *typed, now)));
}

#[test]
fn a_password_field_gives_its_role_and_nothing_else() {
    let mut r = Room::new();
    let f = r.field("Password for ana", "hunter2");
    r.set(f, |c| c.info.secure = true);
    let inner = r.add(f, Class::Text, "hunter2");
    r.set(inner, |c| c.text = Some("hunter2".into()));
    *r.desk.focus.borrow_mut() = Some(f);
    for s in [
        Subject::Keys,
        Subject::Field(row(f)),
        Subject::Field(row(inner)),
        Subject::PressRow(row(inner)),
    ] {
        let p = r.prepare(&s);
        assert_eq!((p.restorable, p.reason.as_deref()), (false, Some("password")), "{s:?}");
        assert!(p.facts.as_ref().unwrap().password);
        let sent = serde_json::to_string(&p).unwrap();
        assert!(
            !sent.contains("hunter2") && !sent.contains("ana") && p.before.is_none(),
            "{sent}"
        );
        let a = r.after("ax-focus", true, true, Some("hunter2"));
        assert_eq!((a.outcome, a.after), (Happened::Unknown, None));
    }
    assert_eq!(r.desk.all.borrow()[f].reads + r.desk.all.borrow()[inner].reads, 0);
    // A field that turned into a password field since is not read or written either.
    let g = r.field("Code", "1");
    let target = r.prepare(&Subject::Field(row(g))).target.unwrap();
    r.set(g, |c| c.info.secure = true);
    assert_eq!(
        r.restore(&target, RestoreKind::Text, t("1"), t("")).outcome,
        Restored::Gone
    );
    assert_eq!(r.text(g), "1");
}

#[test]
fn what_cannot_be_restored_exactly_is_refused_with_a_reason() {
    let mut r = Room::new();
    let why = |f: &dyn Fn(&Room) -> Subject| {
        let mut room = Room::new();
        let s = f(&room);
        let p = room.prepare(&s);
        assert!(!p.restorable && p.before.is_none());
        p.reason.unwrap()
    };
    let field = |r: &Room, f: &dyn Fn(&mut Ctl)| {
        let n = r.field("Body", "text");
        r.set(n, |c| f(c));
        Subject::Field(row(n))
    };
    assert_eq!(why(&|r| field(r, &|c| c.rich = true)), "rich_text");
    assert_eq!(why(&|r| field(r, &|c| c.info.read_only = true)), "read_only");
    assert_eq!(why(&|r| field(r, &|c| c.text = None)), "not_read");
    assert_eq!(why(&|r| field(r, &|c| c.text = Some("x".repeat(100_001)))), "too_long");
    assert_eq!(
        why(&|r| Subject::PressRow(row(r.add(0, Class::Press, "Send")))),
        "not_supported"
    );
    assert_eq!(why(&|r| Subject::PressRow(row(r.field("Body", "")))), "no_change");
    assert_eq!(why(&|_| Subject::Keys), "not_read"); // focus unknown
    assert_eq!(why(&|_| Subject::Nothing), "not_supported");
    let half = |r: &Room| {
        let n = r.add(0, Class::Toggle, "All");
        r.set(n, |c| c.toggled = Some(Toggled::Mixed));
        Subject::PressRow(row(n))
    };
    assert_eq!(why(&half), "not_read");
    // Two choices with one name.
    let twins = |r: &Room| {
        let g = r.add(0, Class::Other, "Size");
        let a = r.add(g, Class::Choice, "Big");
        r.add(g, Class::Choice, "Big");
        r.set(a, |c| c.selected = Some(true));
        Subject::PressRow(row(a))
    };
    assert_eq!(why(&twins), "not_supported");
    // Another process under the same number.
    let f = r.field("Title", "x");
    let other = TargetBinding { pid: 7, start_time: 71 };
    let p = r.bound().prepare("a", other, &Subject::Field(row(f)));
    assert_eq!(p.reason.as_deref(), Some("not_read"));
    // A read that takes longer than the brain waits.
    r.reader.prepare_for = Duration::ZERO;
    assert_eq!(r.prepare(&Subject::Field(row(f))).reason.as_deref(), Some("timeout"));
}

#[test]
fn a_box_is_pressed_back_also_with_three_states_and_through_its_caption() {
    let mut r = Room::new();
    let b = r.add(0, Class::Toggle, "Done");
    let caption = r.add(b, Class::Other, "Done");
    r.set(b, |c| {
        c.toggled = Some(Toggled::Off);
        c.three = true;
    });
    let s = Subject::PressAt(caption as f64, 0.0);
    let p = r.prepare(&s);
    assert_eq!(p.before, Some(On(false)));
    assert_eq!(r.bound().changed("a", ME, &s), None);
    Fake(r.desk.all.clone(), b).toggle();
    let a = r.after("pid-events", true, true, None);
    assert_eq!((a.outcome, a.after), (Happened::Done, Some(On(true))));
    let u = r.restore(&p.target.unwrap(), RestoreKind::Toggle, On(true), On(false));
    assert_eq!((u.outcome, u.now), (Restored::Undone, Some(On(false))));
}

#[test]
fn choices_go_back_by_name() {
    let mut r = Room::new();
    let g = r.add(0, Class::Other, "Size");
    let (a, b) = (r.add(g, Class::Choice, "Small"), r.add(g, Class::Choice, "Big"));
    r.set(a, |c| c.selected = Some(true));
    r.set(b, |c| c.selected = Some(false));
    let p = r.prepare(&Subject::PressRow(row(b)));
    assert_eq!(p.before, Some(t("Small")));
    Fake(r.desk.all.clone(), b).select();
    assert_eq!(r.after("ax-press", true, true, None).after, Some(t("Big")));
    let u = r.restore(&p.target.unwrap(), RestoreKind::Choice, t("Big"), t("Small"));
    assert_eq!((u.outcome, u.now), (Restored::Undone, Some(t("Small"))));
    assert_eq!(r.desk.all.borrow()[a].selected, Some(true));

    // A closed combo box: opened to find the item, and closed again.
    let c = r.add(0, Class::Combo, "Colour");
    let red = r.add(c, Class::Item, "Red");
    r.add(c, Class::Item, "Blue");
    r.set(c, |k| {
        k.text = Some("Blue".into());
        k.folds = true;
        k.open = true;
    });
    let p = r.prepare(&Subject::PressRow(row(red)));
    assert_eq!((p.before, p.facts.unwrap().label), (Some(t("Blue")), "Red".into()));
    Fake(r.desk.all.clone(), red).select();
    r.set(c, |k| k.open = false);
    assert_eq!(r.after("ax-press", true, true, None).outcome, Happened::Done);
    let target = p.target.unwrap();
    let u = r.restore(&target, RestoreKind::Choice, t("Red"), t("Blue"));
    assert_eq!(u.outcome, Restored::Undone);
    assert!(!r.desk.all.borrow()[c].open);
    // An item that is no longer listed.
    let u = r.restore(&target, RestoreKind::Choice, t("Blue"), t("Green"));
    assert_eq!((u.outcome, u.now), (Restored::Failed, Some(t("Blue"))));
    assert!(!r.desk.all.borrow()[c].open);
}

#[test]
fn nothing_is_said_to_be_done_that_was_not_seen() {
    let mut r = Room::new();
    let f = r.field("Title", "old");
    let target = r.prepare(&Subject::Field(row(f))).target.unwrap();
    // Sent to the window, and nothing changed.
    assert_eq!(
        r.after("pid-events", true, true, Some("new")).outcome,
        Happened::Unknown
    );
    // It failed part way, and nothing changed.
    let a = r.after("", false, true, Some("new"));
    assert_eq!((a.outcome, a.after), (Happened::Failed, Some(t("old"))));
    assert_eq!(r.after("", false, false, Some("new")).outcome, Happened::Failed);
    assert_eq!(r.after("dry-run", true, false, Some("new")).outcome, Happened::Failed);
    // Something else arrived than what was typed.
    r.set(f, |c| c.text = Some("other".into()));
    assert_eq!(
        r.after("pid-events", true, true, Some("new")).outcome,
        Happened::Unknown
    );
    // The app takes the write and ignores it: never "undone".
    r.set(f, |c| c.stubborn = true);
    let u = r.restore(&target, RestoreKind::Text, t("other"), t("old"));
    assert_eq!((u.outcome, u.now), (Restored::Failed, Some(t("other"))));
    // An action nobody asked about first.
    let did = Did {
        ok: true,
        posted: true,
        via: "ax-press",
        typed: None,
    };
    assert_eq!(r.bound().after("unknown", did).outcome, Happened::Unknown);
}

#[test]
fn a_change_of_the_user_is_kept() {
    let mut r = Room::new();
    let f = r.field("Title", "theirs");
    let target = r.prepare(&Subject::Field(row(f))).target.unwrap();
    let u = r.restore(&target, RestoreKind::Text, t("ours"), t("old"));
    assert_eq!((u.outcome, u.now), (Restored::Conflict, Some(t("theirs"))));
    assert_eq!(r.text(f), "theirs");
    // Letters that look the same are not the same text.
    r.set(f, |c| c.text = Some("e\u{301}".into()));
    assert_eq!(
        r.restore(&target, RestoreKind::Text, t("\u{e9}"), t("old")).outcome,
        Restored::Conflict
    );
    // Formatted since.
    r.set(f, |c| {
        c.text = Some("ours".into());
        c.rich = true;
    });
    assert_eq!(
        r.restore(&target, RestoreKind::Text, t("ours"), t("old")).outcome,
        Restored::Conflict
    );
    // Only a check: nothing is written.
    r.set(f, |c| c.stubborn = true);
    assert_eq!(
        r.restore(&target, RestoreKind::Text, t("ours"), t("ours")).outcome,
        Restored::Undone
    );
}

#[test]
fn a_target_must_match_in_every_part() {
    let mut r = Room::new();
    let f = r.field("Title", "ours");
    let good = r.prepare(&Subject::Field(row(f))).target.unwrap();
    let mut bad = Vec::new();
    for (i, change) in [
        (|t: &mut UndoTarget| t.pid = None) as fn(&mut UndoTarget),
        |t| t.pid = Some(8),
        |t| t.started = None,
        |t| t.started = Some(1.0),
        |t| t.bundle = "other.exe".into(),
        |t| t.window = "Other".into(),
        |t| t.role = "combo".into(),
        |t| t.label = "Body".into(),
        |t| t.identifier = "x".into(),
        |t| t.path = "1".into(),
        |t| t.path = "0.0".into(),
        |t| t.path = "zero".into(),
    ]
    .into_iter()
    .enumerate()
    {
        let mut target = good.clone();
        change(&mut target);
        if r.restore(&target, RestoreKind::Text, t("ours"), t("old")).outcome != Restored::Gone {
            bad.push(i);
        }
    }
    assert_eq!((bad, r.text(f)), (vec![], "ours".to_string()));
    // A session bound to another app.
    let ask = UndoRestore {
        id: "r".into(),
        target: good.clone(),
        kind: RestoreKind::Text,
        expect: t("ours"),
        value: t("old"),
    };
    let other = TargetBinding { pid: 9, start_time: 1 };
    assert_eq!(
        r.bound().restore(&ask, Some(other), &mut || false).outcome,
        Restored::Gone
    );
    // Stopped: nothing is written.
    assert_eq!(r.bound().restore(&ask, None, &mut || true).outcome, Restored::Failed);
    assert_eq!(r.text(f), "ours");
    // Kinds that don't fit their values, and apps.
    for (kind, e, v) in [
        (RestoreKind::App, On(true), On(false)),
        (RestoreKind::Toggle, t("a"), t("b")),
        (RestoreKind::Text, On(true), On(false)),
    ] {
        assert_eq!(r.restore(&good, kind, e, v).outcome, Restored::Failed);
    }
    // A second window that looks the same: which one is not known after a restart.
    r.reader.captures.clear();
    {
        let mut all = r.desk.all.borrow_mut();
        let (w, k) = (all.len(), all.len() + 1);
        let info = all[0].info.clone();
        let field = all[f].info.clone();
        all.push(Ctl {
            info,
            kids: vec![k],
            ..Default::default()
        });
        all.push(Ctl {
            info: field,
            text: Some("ours".into()),
            parent: Some(w),
            ..Default::default()
        });
    }
    assert_eq!(
        r.restore(&good, RestoreKind::Text, t("ours"), t("old")).outcome,
        Restored::Gone
    );
}

#[test]
fn right_before_the_action_everything_must_be_as_it_was() {
    let mut r = Room::new();
    let (f, g) = (r.field("Title", "old"), r.field("Body", ""));
    *r.desk.focus.borrow_mut() = Some(f);
    assert!(r.prepare(&Subject::Keys).restorable);
    assert_eq!(r.bound().changed("a", ME, &Subject::Keys), None);
    *r.desk.focus.borrow_mut() = Some(g);
    assert_eq!(
        r.bound().changed("a", ME, &Subject::Keys),
        Some("the keyboard focus moved")
    );
    *r.desk.focus.borrow_mut() = Some(f);
    r.set(f, |c| c.text = Some("typed by the user".into()));
    assert_eq!(
        r.bound().changed("a", ME, &Subject::Keys),
        Some("the value changed meanwhile")
    );
    // Asked again after the yes: the new value counts from now on.
    assert_eq!(r.prepare(&Subject::Keys).before, Some(t("typed by the user")));
    assert_eq!(r.bound().changed("a", ME, &Subject::Keys), None);
}

#[test]
fn a_name_that_is_the_value_is_not_a_name() {
    let mut r = Room::new();
    let f = r.field("my secret plan", "my secret plan");
    let p = r.prepare(&Subject::Field(row(f)));
    assert_eq!(
        (p.facts.unwrap().label, p.target.unwrap().label),
        (String::new(), String::new())
    );
    assert!(holds("0612345678", "06-12345678") && holds("a\nb", "a\r\nb") && !holds("ab", "ba"));
}
