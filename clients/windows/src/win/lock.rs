//! Whether the user is at this PC: not while it is locked, nor while another
//! user has the screen (the session is then no longer the active one).

use std::time::{Duration, Instant};

use openpa_client_core::session::AwaySource;
use windows::Win32::System::RemoteDesktop::{
    WTS_CURRENT_SESSION, WTSActive, WTSFreeMemory, WTSINFOEXW, WTSQuerySessionInformationW, WTSSessionInfoEx,
};
use windows::core::PWSTR;

/// `WTS_SESSIONSTATE_LOCK` (since Windows 8.1).
const LOCKED: i32 = 0;
/// Asked before every step, so one answer serves for a moment.
const FRESH: Duration = Duration::from_millis(100);

/// None: the system does not say.
pub(super) fn is_away() -> Option<bool> {
    let (mut buf, mut len) = (PWSTR::null(), 0u32);
    // SAFETY: on success the system fills `buf` with `len` bytes, freed below.
    unsafe { WTSQuerySessionInformationW(None, WTS_CURRENT_SESSION, WTSSessionInfoEx, &mut buf, &mut len) }.ok()?;
    let mut away = None;
    if !buf.is_null() && len as usize >= size_of::<WTSINFOEXW>() {
        // SAFETY: the buffer holds a WTSINFOEXW; level 1 is the only level.
        let info = unsafe { buf.0.cast::<WTSINFOEXW>().read_unaligned() };
        if info.Level == 1 {
            // SAFETY: level 1 says this member of the union is set.
            let s = unsafe { info.Data.WTSInfoExLevel1 };
            away = Some(s.SessionState != WTSActive || s.SessionFlags == LOCKED);
        }
    }
    // SAFETY: memory of the call above, freed once.
    unsafe { WTSFreeMemory(buf.0.cast()) };
    away
}

/// For `RunHooks::away`. When the system does not answer, what it said last holds.
pub fn watch() -> AwaySource {
    let mut last: Option<(Instant, bool)> = None;
    Box::new(move || {
        if let Some((at, away)) = last
            && at.elapsed() < FRESH
        {
            return away;
        }
        let away = is_away().unwrap_or(last.is_some_and(|(_, a)| a));
        last = Some((Instant::now(), away));
        away
    })
}
