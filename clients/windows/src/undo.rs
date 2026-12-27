//! What undo makes of a UI Automation control. Pure, so it is tested on any
//! OS; `win::undo` reads the raw properties.

use openpa_client_core::undo::{Class, Info, Style};

use crate::uia::{control, role};

/// The properties undo reads of one control. For a password field only
/// `control_type` and `is_password` are read.
#[derive(Debug, Clone, Default)]
pub struct Raw {
    pub control_type: i32,
    pub is_password: bool,
    pub name: String,
    pub automation_id: String,
    pub class_name: String,
    pub framework: String,
    pub aria_role: String,
    pub is_enabled: bool,
    /// ValuePattern: whether it is there, and read-only.
    pub value: Option<bool>,
    pub toggle: bool,
    pub selection_item: bool,
    /// One of the target's top-level windows.
    pub window: bool,
    /// The program's file name, lower case.
    pub exe: String,
}

pub fn info(r: Raw) -> Info {
    let role = role(r.control_type).to_string();
    if r.is_password {
        return Info {
            role,
            secure: true,
            ..Default::default()
        };
    }
    let class = match r.control_type {
        control::EDIT => Class::Text,
        // Read-only, or no value of its own: only its items can be chosen.
        control::COMBO_BOX if r.value == Some(false) => Class::Text,
        control::COMBO_BOX => Class::Combo,
        control::CHECK_BOX | control::BUTTON | control::LIST_ITEM if r.toggle => Class::Toggle,
        control::RADIO_BUTTON | control::TAB_ITEM if r.selection_item => Class::Choice,
        control::LIST_ITEM => Class::Item,
        control::DOCUMENT => Class::Page,
        control::BUTTON
        | control::CHECK_BOX
        | control::RADIO_BUTTON
        | control::TAB_ITEM
        | control::HYPERLINK
        | control::MENU_ITEM
        | control::SPLIT_BUTTON
        | control::TREE_ITEM
        | control::DATA_ITEM
        | control::SLIDER
        | control::SPINNER => Class::Press,
        _ => Class::Other,
    };
    Info {
        search: class == Class::Text
            && (r.aria_role.eq_ignore_ascii_case("searchbox")
                || r.class_name == "OmniboxViewViews"
                || r.automation_id == "urlbar-input"),
        // The text of classic Notepad: an Edit with the number 15.
        editor: r.exe == "notepad.exe" && r.class_name == "Edit" && r.automation_id == "15",
        role,
        class,
        name: r.name,
        identifier: r.automation_id,
        secure: false,
        enabled: r.is_enabled,
        read_only: r.value == Some(true),
        window: r.window,
    }
}

/// Plain only when that is known: plain text put back into a field that can
/// hold formatting would throw the formatting away. In a web page such a
/// field shows its content as children; an `<input>` never does, and an
/// empty one with several lines could be either.
pub fn style(class_name: &str, framework: &str, aria_properties: &str, has_children: bool, text: &str) -> Style {
    if matches!(framework, "Chrome" | "Gecko") {
        let empty = text.trim_matches(['\r', '\n']).is_empty();
        return if has_children {
            Style::Rich
        } else if empty && aria_properties.contains("multiline=true") {
            Style::Unknown
        } else {
            Style::Plain
        };
    }
    let class = class_name.to_ascii_lowercase();
    if class.contains("rich") {
        return Style::Rich;
    }
    let plain = matches!(
        class.as_str(),
        "edit" | "textbox" | "tedit" | "tmemo" | "qlineedit" | "qplaintextedit"
    ) || class.contains(".edit.");
    if plain { Style::Plain } else { Style::Unknown }
}

/// A process creation time (100 ns ticks since 1601) in seconds since 1970.
pub fn since_1970(filetime: u64) -> f64 {
    (filetime as i64 - 116_444_736_000_000_000) as f64 / 1e7
}

/// `C:\Windows\notepad.exe` is the app `notepad` and the program `notepad.exe`.
pub fn names(image_path: &str) -> (String, String) {
    let exe = image_path
        .rsplit(['\\', '/'])
        .next()
        .unwrap_or_default()
        .to_ascii_lowercase();
    (exe.trim_end_matches(".exe").to_string(), exe)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn class(control_type: i32, value: Option<bool>, toggle: bool, selection_item: bool) -> Class {
        info(Raw {
            control_type,
            value,
            toggle,
            selection_item,
            ..Default::default()
        })
        .class
    }

    #[test]
    fn controls_sort_into_what_undo_can_do() {
        assert_eq!(class(control::EDIT, Some(false), false, false), Class::Text);
        assert_eq!(class(control::COMBO_BOX, Some(false), false, false), Class::Text);
        assert_eq!(class(control::COMBO_BOX, Some(true), false, false), Class::Combo);
        assert_eq!(class(control::COMBO_BOX, None, false, false), Class::Combo);
        assert_eq!(class(control::CHECK_BOX, None, true, false), Class::Toggle);
        assert_eq!(class(control::BUTTON, None, true, false), Class::Toggle);
        assert_eq!(class(control::BUTTON, None, false, false), Class::Press);
        assert_eq!(class(control::RADIO_BUTTON, None, false, true), Class::Choice);
        assert_eq!(class(control::LIST_ITEM, None, false, true), Class::Item);
        assert_eq!(class(control::DOCUMENT, Some(false), false, false), Class::Page);
        assert_eq!(class(control::TEXT, None, false, false), Class::Other);
    }

    #[test]
    fn a_password_field_keeps_only_its_role() {
        let i = info(Raw {
            control_type: control::EDIT,
            is_password: true,
            name: "PIN of Ana".into(),
            automation_id: "pin".into(),
            ..Default::default()
        });
        let want = Info {
            role: "field".into(),
            secure: true,
            ..Default::default()
        };
        assert_eq!(i, want);
    }

    #[test]
    fn a_field_is_plain_only_when_that_is_known() {
        assert_eq!(style("Edit", "Win32", "", false, "a"), Style::Plain);
        assert_eq!(style("TextBox", "WPF", "", true, "a"), Style::Plain);
        assert_eq!(
            style("WindowsForms10.EDIT.app.0.1", "WinForm", "", false, ""),
            Style::Plain
        );
        assert_eq!(
            style("WindowsForms10.RichEdit20W.app", "WinForm", "", false, ""),
            Style::Rich
        );
        assert_eq!(style("RichEditD2DPT", "Win32", "", false, ""), Style::Rich);
        assert_eq!(style("Something", "", "", false, "a"), Style::Unknown);
        assert_eq!(style("", "Chrome", "multiline=false", false, ""), Style::Plain);
        assert_eq!(style("", "Chrome", "multiline=true", false, "a"), Style::Plain);
        assert_eq!(style("", "Chrome", "multiline=true", false, "\n"), Style::Unknown);
        assert_eq!(style("", "Gecko", "multiline=true", true, "a"), Style::Rich);
    }

    #[test]
    fn search_and_editor_only_when_certain() {
        let i = |class_name: &str, id: &str, aria: &str, exe: &str| {
            let i = info(Raw {
                control_type: control::EDIT,
                class_name: class_name.into(),
                automation_id: id.into(),
                aria_role: aria.into(),
                exe: exe.into(),
                name: "Search".into(),
                ..Default::default()
            });
            (i.search, i.editor)
        };
        assert_eq!(i("Edit", "15", "", "notepad.exe"), (false, true));
        assert_eq!(i("Edit", "1152", "", "notepad.exe"), (false, false)); // its Find box
        assert_eq!(i("Edit", "15", "", "chat.exe"), (false, false)); // named Search, which proves nothing
        assert_eq!(i("", "q", "searchbox", "chrome.exe"), (true, false));
        assert_eq!(i("OmniboxViewViews", "", "", "chrome.exe"), (true, false));
    }

    #[test]
    fn times_and_names() {
        assert_eq!(since_1970(116_444_736_000_000_000 + 15_000_000), 1.5);
        assert_eq!(
            names("C:\\Windows\\Notepad.exe"),
            ("notepad".into(), "notepad.exe".into())
        );
    }
}
