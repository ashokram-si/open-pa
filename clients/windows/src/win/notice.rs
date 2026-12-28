//! One system notification (a toast) while the user is away. Never run on a
//! real PC yet: type-checked only.

use std::time::Duration;

use windows::Data::Xml::Dom::XmlDocument;
use windows::UI::Notifications::{NotificationSetting, ToastNotification, ToastNotificationManager, ToastNotifier};
use windows::Win32::System::SystemInformation::GetTickCount;
use windows::Win32::UI::Input::KeyboardAndMouse::{GetLastInputInfo, LASTINPUTINFO};
use windows::core::{HSTRING, Result, h};

/// The `identifier` in tauri.conf.json: the installer puts it on the app's
/// Start menu entry, and Windows shows toasts only of an app it knows.
const APP: &str = "io.github.ashokram-si.openpa.desktop";
const TAG: &HSTRING = h!("away");

fn notifier() -> Result<ToastNotifier> {
    ToastNotificationManager::CreateToastNotifierWithId(&HSTRING::from(APP))
}

/// Only a clear no. Windows also fails to answer for an app that has not
/// shown one yet, and that is not a no.
pub fn refused() -> bool {
    notifier()
        .and_then(|n| n.Setting())
        .is_ok_and(|s| s != NotificationSetting::Enabled)
}

pub fn idle() -> Option<Duration> {
    if super::lock::is_away() == Some(true) {
        return Some(Duration::MAX);
    }
    let mut info = LASTINPUTINFO {
        cbSize: size_of::<LASTINPUTINFO>() as u32,
        dwTime: 0,
    };
    // SAFETY: a struct of ours with its size set.
    if !unsafe { GetLastInputInfo(&mut info) }.as_bool() {
        return None;
    }
    // SAFETY: no arguments. Both count milliseconds and wrap after 49 days.
    let now = unsafe { GetTickCount() };
    Some(Duration::from_millis(now.wrapping_sub(info.dwTime).into()))
}

pub fn post(text: &str) -> Result<()> {
    let xml = XmlDocument::new()?;
    xml.LoadXml(h!(
        "<toast><visual><binding template=\"ToastGeneric\"><text>Open PA</text><text></text></binding></visual><audio silent=\"true\"/></toast>"
    ))?;
    // As text, never as markup.
    xml.GetElementsByTagName(h!("text"))?
        .Item(1)?
        .AppendChild(&xml.CreateTextNode(&HSTRING::from(text))?)?;
    let toast = ToastNotification::CreateToastNotification(&xml)?;
    toast.SetTag(TAG)?;
    notifier()?.Show(&toast)
}

pub fn clear() {
    let _ =
        ToastNotificationManager::History().and_then(|h| h.RemoveGroupedTagWithId(TAG, h!(""), &HSTRING::from(APP)));
}
