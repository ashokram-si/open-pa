//! Undo's view of the bound app through UI Automation: the live control
//! behind [`openpa_client_core::undo`]. Reads happen now, never from the
//! cache; of a password field nothing but its type is read. Every write goes
//! through a control pattern, never the pointer or the keyboard, and says
//! nothing about success: the core reads the value back.

use std::rc::Rc;

use openpa_client_core::privacy::TargetBinding;
use openpa_client_core::undo::{Class, Info, Node, Style, Toggled, Who};
use windows::Win32::Foundation::POINT;
use windows::Win32::UI::Accessibility::{
    IUIAutomation, IUIAutomationElement, IUIAutomationExpandCollapsePattern, IUIAutomationSelectionItemPattern,
    IUIAutomationSelectionPattern, IUIAutomationTogglePattern, IUIAutomationValuePattern, ToggleState_Off,
    ToggleState_On, TreeScope_Children, UIA_AriaPropertiesPropertyId, UIA_AriaRolePropertyId,
    UIA_ExpandCollapsePatternId, UIA_SelectionItemPatternId, UIA_SelectionPatternId, UIA_TogglePatternId,
    UIA_ValuePatternId,
};
use windows::core::BSTR;

use super::probe;
use crate::undo::{self, Raw};
use crate::winlist;

struct App {
    uia: IUIAutomation,
    /// Its top-level windows, as UI Automation starts from them.
    windows: Vec<isize>,
    exe: String,
}

#[derive(Clone)]
pub struct Control {
    e: IUIAutomationElement,
    app: Rc<App>,
}

pub fn who(pid: u32) -> Option<Who> {
    let start_time = probe::start_time(pid)?;
    let (app, bundle) = undo::names(&probe::image_path(pid)?);
    Some(Who {
        binding: TargetBinding { pid, start_time },
        started: undo::since_1970(start_time),
        app,
        bundle,
    })
}

fn app(uia: &IUIAutomation, pid: u32) -> Option<Rc<App>> {
    let who = who(pid)?;
    let all = probe::windows();
    let mut windows = Vec::new();
    for (hwnd, w) in &all {
        if w.owner == who.binding {
            let (owner, root) = probe::owner_of(probe::hwnd(*hwnd));
            if owner == pid {
                windows.push(root);
            }
        }
    }
    let classes: Vec<(isize, String)> = windows
        .iter()
        .map(|h| (*h, probe::class_name(probe::hwnd(*h))))
        .collect();
    let classes: Vec<(isize, &str)> = classes.iter().map(|(h, c)| (*h, c.as_str())).collect();
    Some(Rc::new(App {
        uia: uia.clone(),
        windows: winlist::ax_windows(&classes),
        exe: who.bundle,
    }))
}

/// Only an element of this very process.
fn own(e: IUIAutomationElement, target: TargetBinding, uia: &IUIAutomation) -> Option<Control> {
    // SAFETY: a property read on a live element.
    let pid = unsafe { e.CurrentProcessId() }.ok()? as u32;
    if pid != target.pid || probe::start_time(pid) != Some(target.start_time) {
        return None;
    }
    Some(Control { e, app: app(uia, pid)? })
}

pub fn control(uia: &IUIAutomation, target: TargetBinding, e: IUIAutomationElement) -> Option<Control> {
    own(e, target, uia)
}

pub fn windows(uia: &IUIAutomation, pid: u32) -> Vec<Control> {
    let Some(app) = app(uia, pid) else { return Vec::new() };
    app.windows
        .iter()
        // SAFETY: a window of this process; a closed one fails harmlessly.
        .filter_map(|h| unsafe { uia.ElementFromHandle(probe::hwnd(*h)) }.ok())
        .map(|e| Control { e, app: app.clone() })
        .collect()
}

/// The control keys go to: UI Automation's focused element while the app is
/// in front, else the window Background keys are sent to, when that window
/// is itself the control. A container's own focus is not known then: None.
pub fn focused(uia: &IUIAutomation, target: TargetBinding) -> Option<Control> {
    // SAFETY: read-only queries.
    if let Some(c) = unsafe { uia.GetFocusedElement() }
        .ok()
        .and_then(|e| own(e, target, uia))
    {
        return Some(c);
    }
    let hwnd = super::input::focus_window(target).ok()?;
    // SAFETY: a window of the target; a closed one fails harmlessly.
    let c = own(unsafe { uia.ElementFromHandle(hwnd) }.ok()?, target, uia)?;
    let i = c.info()?;
    (i.secure || !matches!(i.class, Class::Other | Class::Page)).then_some(c)
}

pub fn at(uia: &IUIAutomation, target: TargetBinding, (x, y): (f64, f64)) -> Option<Control> {
    let p = POINT {
        x: x.round() as i32,
        y: y.round() as i32,
    };
    // Another app's window may lie over the target: then it is not known what
    // a click sent to the target's window lands on.
    // SAFETY: a read-only query.
    own(unsafe { uia.ElementFromPoint(p) }.ok()?, target, uia)
}

impl Control {
    fn value_pattern(&self) -> Option<IUIAutomationValuePattern> {
        // SAFETY: a pattern query on a live element; the same goes for every
        // call below: a dead element answers with an error.
        unsafe { self.e.GetCurrentPatternAs(UIA_ValuePatternId) }.ok()
    }

    fn string(&self, id: windows::Win32::UI::Accessibility::UIA_PROPERTY_ID) -> String {
        unsafe { self.e.GetCurrentPropertyValue(id) }
            .ok()
            .and_then(|v| BSTR::try_from(&v).ok())
            .map(|s| s.to_string())
            .unwrap_or_default()
    }
}

impl Node for Control {
    fn info(&self) -> Option<Info> {
        let e = &self.e;
        unsafe {
            let control_type = e.CurrentControlType().ok()?.0;
            // Unknown: treat as a secret.
            if e.CurrentIsPassword().map(|b| b.as_bool()).unwrap_or(true) {
                return Some(undo::info(Raw {
                    control_type,
                    is_password: true,
                    ..Default::default()
                }));
            }
            let hwnd = e.CurrentNativeWindowHandle().map(|h| h.0 as isize).unwrap_or(0);
            Some(undo::info(Raw {
                control_type,
                is_password: false,
                name: e.CurrentName().ok()?.to_string(),
                automation_id: e.CurrentAutomationId().ok()?.to_string(),
                class_name: e.CurrentClassName().map(|s| s.to_string()).unwrap_or_default(),
                framework: e.CurrentFrameworkId().map(|s| s.to_string()).unwrap_or_default(),
                aria_role: self.string(UIA_AriaRolePropertyId),
                is_enabled: e.CurrentIsEnabled().map(|b| b.as_bool()).unwrap_or(false),
                value: self
                    .value_pattern()
                    .map(|p| p.CurrentIsReadOnly().map(|b| b.as_bool()).unwrap_or(true)),
                toggle: e
                    .GetCurrentPatternAs::<IUIAutomationTogglePattern>(UIA_TogglePatternId)
                    .is_ok(),
                selection_item: e
                    .GetCurrentPatternAs::<IUIAutomationSelectionItemPattern>(UIA_SelectionItemPatternId)
                    .is_ok(),
                window: hwnd != 0 && self.app.windows.contains(&hwnd),
                exe: self.app.exe.clone(),
            }))
        }
    }

    fn text(&self) -> Option<String> {
        unsafe {
            // Asked again here: a field can turn into a password field.
            if self.e.CurrentIsPassword().map(|b| b.as_bool()).unwrap_or(true) {
                return None;
            }
            if let Some(p) = self.value_pattern() {
                return p.CurrentValue().ok().map(|v| v.to_string());
            }
            // A combo box without a value: the name of its one chosen item.
            let p: IUIAutomationSelectionPattern = self.e.GetCurrentPatternAs(UIA_SelectionPatternId).ok()?;
            let chosen = p.GetCurrentSelection().ok()?;
            if chosen.Length().ok()? != 1 {
                return None;
            }
            chosen.GetElement(0).ok()?.CurrentName().ok().map(|s| s.to_string())
        }
    }

    fn toggled(&self) -> Option<Toggled> {
        let state = unsafe {
            self.e
                .GetCurrentPatternAs::<IUIAutomationTogglePattern>(UIA_TogglePatternId)
                .ok()?
                .CurrentToggleState()
                .ok()?
        };
        Some(match state {
            s if s == ToggleState_On => Toggled::On,
            s if s == ToggleState_Off => Toggled::Off,
            _ => Toggled::Mixed,
        })
    }

    fn selected(&self) -> Option<bool> {
        unsafe {
            self.e
                .GetCurrentPatternAs::<IUIAutomationSelectionItemPattern>(UIA_SelectionItemPatternId)
                .ok()?
                .CurrentIsSelected()
                .ok()
                .map(|b| b.as_bool())
        }
    }

    fn style(&self, text: &str) -> Style {
        let (class, framework) = unsafe {
            let (Ok(c), Ok(f)) = (self.e.CurrentClassName(), self.e.CurrentFrameworkId()) else {
                return Style::Unknown;
            };
            (c.to_string(), f.to_string())
        };
        let aria = self.string(UIA_AriaPropertiesPropertyId);
        undo::style(&class, &framework, &aria, !self.children().is_empty(), text)
    }

    fn parent(&self) -> Option<Self> {
        let e = unsafe { self.app.uia.ControlViewWalker().ok()?.GetParentElement(&self.e) }.ok()?;
        Some(Control {
            e,
            app: self.app.clone(),
        })
    }

    fn children(&self) -> Vec<Self> {
        let list = unsafe {
            self.app
                .uia
                .ControlViewCondition()
                .and_then(|c| self.e.FindAll(TreeScope_Children, &c))
        };
        let Ok(list) = list else { return Vec::new() };
        let n = unsafe { list.Length() }.unwrap_or(0);
        (0..n)
            .filter_map(|i| unsafe { list.GetElement(i) }.ok())
            .map(|e| Control {
                e,
                app: self.app.clone(),
            })
            .collect()
    }

    fn same(&self, other: &Self) -> bool {
        unsafe { self.app.uia.CompareElements(&self.e, &other.e) }
            .map(|b| b.as_bool())
            .unwrap_or(false)
    }

    fn set_text(&self, text: &str) {
        if let Some(p) = self.value_pattern() {
            let _ = unsafe { p.SetValue(&BSTR::from(text)) };
        }
    }

    fn toggle(&self) {
        unsafe {
            if let Ok(p) = self
                .e
                .GetCurrentPatternAs::<IUIAutomationTogglePattern>(UIA_TogglePatternId)
            {
                let _ = p.Toggle();
            }
        }
    }

    fn select(&self) {
        unsafe {
            if let Ok(p) = self
                .e
                .GetCurrentPatternAs::<IUIAutomationSelectionItemPattern>(UIA_SelectionItemPatternId)
            {
                let _ = p.Select();
            }
        }
    }

    fn expand(&self, open: bool) {
        unsafe {
            if let Ok(p) = self
                .e
                .GetCurrentPatternAs::<IUIAutomationExpandCollapsePattern>(UIA_ExpandCollapsePatternId)
            {
                let _ = if open { p.Expand() } else { p.Collapse() };
            }
        }
    }
}
