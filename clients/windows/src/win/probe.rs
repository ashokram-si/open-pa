//! Process identity (OpenProcess plus GetProcessTimes) and the top-level
//! window list (EnumWindows, visible, not cloaked). The decisions are in
//! [`crate::winlist`]; this only reads the raw values.

use std::collections::HashMap;
use std::ffi::c_void;

use openpa_client_core::privacy::{self, ProcessProbe, WindowInfo, is_never_touch};
use windows::Win32::Foundation::{CloseHandle, FILETIME, HANDLE, HWND, LPARAM, RECT, WAIT_TIMEOUT};
use windows::Win32::Graphics::Dwm::{DWMWA_CLOAKED, DWMWA_EXTENDED_FRAME_BOUNDS, DwmGetWindowAttribute};
use windows::Win32::System::Diagnostics::ToolHelp::{
    CreateToolhelp32Snapshot, PROCESSENTRY32W, Process32FirstW, Process32NextW, TH32CS_SNAPPROCESS,
};
use windows::Win32::System::Threading::{
    GetProcessTimes, OpenProcess, PROCESS_NAME_WIN32, PROCESS_QUERY_LIMITED_INFORMATION, PROCESS_SYNCHRONIZE,
    QueryFullProcessImageNameW, WaitForSingleObject,
};
use windows::Win32::UI::WindowsAndMessaging::{
    EnumChildWindows, EnumWindows, GW_OWNER, GWL_EXSTYLE, GetClassNameW, GetWindow, GetWindowDisplayAffinity,
    GetWindowLongPtrW, GetWindowRect, GetWindowTextW, GetWindowThreadProcessId, IsIconic, IsWindowVisible,
    WS_EX_APPWINDOW, WS_EX_LAYERED, WS_EX_TOOLWINDOW, WS_EX_TRANSPARENT,
};
use windows::core::{BOOL, PWSTR};

use crate::winlist::{self, RawWindow};

struct Process(HANDLE);

impl Drop for Process {
    fn drop(&mut self) {
        // SAFETY: the handle came from OpenProcess and is closed once.
        unsafe {
            let _ = CloseHandle(self.0);
        }
    }
}

fn open(pid: u32) -> Option<Process> {
    if pid == 0 {
        return None;
    }
    // SAFETY: query access plus SYNCHRONIZE (to tell a live process from an
    // exited one); the handle is owned by Process.
    unsafe { OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_SYNCHRONIZE, false, pid) }
        .ok()
        .map(Process)
}

/// The creation time of a running process (FILETIME ticks), None when the
/// pid is gone, has exited, or cannot be opened.
pub fn start_time(pid: u32) -> Option<u64> {
    let p = open(pid)?;
    // A process object outlives its process while anyone holds a handle.
    // Signalled means exited. (GetProcessTimes' exit time is undefined while
    // the process runs, so it cannot answer this.)
    // SAFETY: a zero timeout wait on a handle we own.
    if unsafe { WaitForSingleObject(p.0, 0) } != WAIT_TIMEOUT {
        return None;
    }
    let (mut created, mut exited, mut kernel, mut user) = (
        FILETIME::default(),
        FILETIME::default(),
        FILETIME::default(),
        FILETIME::default(),
    );
    // SAFETY: four valid out pointers for the duration of the call.
    unsafe { GetProcessTimes(p.0, &mut created, &mut exited, &mut kernel, &mut user) }.ok()?;
    let t = winlist::filetime(created.dwLowDateTime, created.dwHighDateTime);
    (t != 0).then_some(t)
}

/// The program at the brain's end of our connection, as its pid and start time
/// (a pid alone is used again). None for a process we may not look at.
pub fn far_end((me, far): (std::net::SocketAddr, std::net::SocketAddr)) -> Option<String> {
    use windows::Win32::NetworkManagement::IpHelper::{GetExtendedTcpTable, TCP_TABLE_OWNER_PID_CONNECTIONS};
    const AF_INET: u32 = 2;
    let mut words: Vec<u32> = Vec::new();
    // The table can grow between two calls, so ask again with the new size.
    for _ in 0..5 {
        let mut size = (words.len() * 4) as u32;
        let buffer = (size > 0).then(|| words.as_mut_ptr().cast::<c_void>());
        // SAFETY: `size` is the size in bytes of the buffer, which is aligned
        // for the table's u32 fields; without a buffer only the size is written.
        let r = unsafe { GetExtendedTcpTable(buffer, &mut size, false, AF_INET, TCP_TABLE_OWNER_PID_CONNECTIONS, 0) };
        if r == 0 && buffer.is_some() {
            let rows: Vec<[u32; 6]> = words[1..]
                .chunks_exact(6)
                .take(words[0] as usize)
                .map(|c| c.try_into().expect("six fields"))
                .collect();
            let pid = winlist::far_end_pid(&rows, me, far)?;
            return Some(format!("pid {pid} at {}", start_time(pid)?));
        }
        words.resize((size as usize).div_ceil(4) + 6 * 16, 0);
    }
    None
}

/// [`start_time`] remembered per pid for one read (a tree has thousands of
/// nodes from a handful of processes).
pub fn memo_start_time() -> impl Fn(u32) -> Option<u64> {
    let seen = std::cell::RefCell::new(HashMap::new());
    move |pid| *seen.borrow_mut().entry(pid).or_insert_with(|| start_time(pid))
}

/// Full image path of a process (for `--private NAME`).
pub fn image_path(pid: u32) -> Option<String> {
    let p = open(pid)?;
    let mut buf = vec![0u16; 1024];
    let mut len = buf.len() as u32;
    // SAFETY: buf holds len u16s; len is updated to the written length.
    unsafe { QueryFullProcessImageNameW(p.0, PROCESS_NAME_WIN32, PWSTR(buf.as_mut_ptr()), &mut len) }.ok()?;
    Some(String::from_utf16_lossy(&buf[..len as usize]))
}

pub fn hwnd(raw: isize) -> HWND {
    HWND(raw as *mut c_void)
}

pub fn pid_of(h: HWND) -> u32 {
    let mut pid = 0u32;
    // SAFETY: valid out pointer; an invalid hwnd yields pid 0.
    unsafe { GetWindowThreadProcessId(h, Some(&mut pid)) };
    pid
}

unsafe extern "system" fn collect(h: HWND, lparam: LPARAM) -> BOOL {
    // SAFETY: lparam is the &mut Vec<HWND> passed to EnumWindows or
    // EnumChildWindows below, alive for the call.
    let out = unsafe { &mut *(lparam.0 as *mut Vec<HWND>) };
    out.push(h);
    BOOL(1)
}

/// Every top-level window, topmost first.
pub fn raw_windows() -> Vec<RawWindow> {
    let mut hwnds: Vec<HWND> = Vec::new();
    // SAFETY: the callback only pushes into `hwnds`, which outlives the call.
    if unsafe { EnumWindows(Some(collect), LPARAM(&mut hwnds as *mut Vec<HWND> as isize)) }.is_err() {
        return Vec::new();
    }
    hwnds.into_iter().map(raw_window).collect()
}

pub fn class_name(h: HWND) -> String {
    let mut buf = [0u16; 256];
    // SAFETY: buf is a valid out buffer; a stale handle yields 0 characters.
    let n = unsafe { GetClassNameW(h, &mut buf) };
    String::from_utf16_lossy(&buf[..n.max(0) as usize])
}

/// A window's title (only read to list the windows `--private NAME`
/// considered when none matched).
pub fn title(raw: isize) -> String {
    let mut buf = [0u16; 256];
    // SAFETY: buf is a valid out buffer; a stale handle yields 0 characters.
    let n = unsafe { GetWindowTextW(hwnd(raw), &mut buf) };
    String::from_utf16_lossy(&buf[..n.max(0) as usize])
}

/// A Store app frame's child windows as (class, pid, hwnd); empty for any
/// other window (only the frame is ever re-attributed, see winlist::owner).
fn hosted(h: HWND, class: &str) -> Vec<(String, u32, isize)> {
    if class != winlist::FRAME_HOST_CLASS {
        return Vec::new();
    }
    let mut children: Vec<HWND> = Vec::new();
    // SAFETY: the callback only pushes into `children`, which outlives the call.
    let _ = unsafe { EnumChildWindows(Some(h), Some(collect), LPARAM(&mut children as *mut Vec<HWND> as isize)) };
    children
        .into_iter()
        .map(|c| (class_name(c), pid_of(c), c.0 as isize))
        .collect()
}

/// The app process a top-level window belongs to, and the window UI
/// Automation starts from (a Store app's CoreWindow, else the window).
pub fn owner_of(h: HWND) -> (u32, isize) {
    let class = class_name(h);
    let pid = pid_of(h);
    let raw = RawWindow {
        hwnd: h.0 as isize,
        pid,
        hosted: hosted(h, &class),
        frame_host: frame_host(pid, &class),
        class,
        ..Default::default()
    };
    winlist::owner(&raw)
}

/// The window's process is ApplicationFrameHost.exe; only asked for windows
/// of the Store frame class (an image path read per frame, not per window).
fn frame_host(pid: u32, class: &str) -> bool {
    class == winlist::FRAME_HOST_CLASS && image_path(pid).is_some_and(|p| winlist::is_frame_host_image(&p))
}

fn raw_window(h: HWND) -> RawWindow {
    // SAFETY: read-only queries on a window handle; a stale handle fails harmlessly.
    unsafe {
        let mut cloaked = 0u32;
        let cloaked =
            DwmGetWindowAttribute(h, DWMWA_CLOAKED, &mut cloaked as *mut u32 as *mut c_void, 4).is_ok() && cloaked != 0;
        let mut r = RECT::default();
        if DwmGetWindowAttribute(
            h,
            DWMWA_EXTENDED_FRAME_BOUNDS,
            &mut r as *mut RECT as *mut c_void,
            size_of::<RECT>() as u32,
        )
        .is_err()
        {
            let _ = GetWindowRect(h, &mut r);
        }
        let ex = GetWindowLongPtrW(h, GWL_EXSTYLE) as u32;
        let class = class_name(h);
        let pid = pid_of(h);
        RawWindow {
            hwnd: h.0 as isize,
            pid,
            owned_by: GetWindow(h, GW_OWNER).map_or(0, |o| o.0 as isize),
            hosted: hosted(h, &class),
            frame_host: frame_host(pid, &class),
            class,
            visible: IsWindowVisible(h).as_bool(),
            cloaked,
            iconic: IsIconic(h).as_bool(),
            tool: ex & WS_EX_TOOLWINDOW.0 != 0 && ex & WS_EX_APPWINDOW.0 == 0,
            bounds: [r.left, r.top, r.right, r.bottom],
            see_through: ex & (WS_EX_LAYERED.0 | WS_EX_TRANSPARENT.0) != 0,
            excluded_from_capture: {
                let mut affinity = 0u32;
                // An unreadable affinity counts as excluded: it never covers a vault.
                GetWindowDisplayAffinity(h, &mut affinity).is_err() || affinity != 0
            },
        }
    }
}

/// Visible top-level windows with their app instance, topmost first.
pub fn windows() -> Vec<(isize, WindowInfo)> {
    winlist::window_infos(&raw_windows(), &start_time)
}

/// On-screen password manager windows, `[x, y, w, h]` (winlist::password_manager_rects).
pub fn password_manager_windows() -> Vec<[f64; 4]> {
    password_manager_windows_for(None)
}

/// On-screen password manager windows for `target_pid` (Private mode: only
/// that process's own windows can cover its vaults; None for full screen).
pub fn password_manager_windows_for(target_pid: Option<u32>) -> Vec<[f64; 4]> {
    let seen = std::cell::RefCell::new(HashMap::new());
    let exe = |pid: u32| seen.borrow_mut().entry(pid).or_insert_with(|| image_path(pid)).clone();
    let (family, helpers) = (Family::read(), std::cell::RefCell::new(HashMap::new()));
    let helper = |pid: u32| *helpers.borrow_mut().entry(pid).or_insert_with(|| family.is_helper(pid));
    winlist::password_manager_rects_for(&raw_windows(), target_pid, &exe, &helper, &title)
}

/// The real process probe for the frame guard.
pub struct WinProbe;

impl ProcessProbe for WinProbe {
    fn start_time(&self, pid: u32) -> Option<u64> {
        start_time(pid)
    }
    fn never_touch(&self, pid: u32) -> bool {
        never_touch(pid)
    }
}

/// Which process started which, read in one go.
struct Family(HashMap<u32, u32>);

impl Family {
    fn read() -> Family {
        let mut all = HashMap::new();
        // SAFETY: a snapshot handle we own and close once; `e` is a valid out
        // struct of the size it says.
        unsafe {
            if let Ok(h) = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0) {
                let h = Process(h);
                let mut e = PROCESSENTRY32W {
                    dwSize: size_of::<PROCESSENTRY32W>() as u32,
                    ..Default::default()
                };
                let mut next = Process32FirstW(h.0, &mut e);
                while next.is_ok() {
                    all.insert(e.th32ProcessID, e.th32ParentProcessID);
                    next = Process32NextW(h.0, &mut e);
                }
            }
        }
        Family(all)
    }

    /// The parent while it still runs: a pid is used again, and a parent is
    /// never younger than its child.
    fn parent(&self, pid: u32) -> Option<u32> {
        let up = *self.0.get(&pid)?;
        (start_time(up)? <= start_time(pid)?).then_some(up)
    }

    /// A helper of an app never touched (`privacy::is_helper`).
    fn is_helper(&self, pid: u32) -> bool {
        let Some(exe) = image_path(pid) else { return false };
        let up = std::iter::successors(self.parent(pid), |p| self.parent(*p));
        let ancestors: Vec<String> = up.take(8).filter_map(image_path).collect();
        privacy::is_helper(&exe, &ancestors)
    }
}

/// A process Open PA leaves alone: itself, a password manager or a helper of
/// one, an app the user added, or one that shows a system password window. A running process
/// whose program cannot be read counts too.
pub fn never_touch(pid: u32) -> bool {
    if pid == std::process::id() {
        return true;
    }
    let Some(exe) = image_path(pid) else {
        return start_time(pid).is_some();
    };
    let family = Family::read();
    let helper = |pid: u32| family.is_helper(pid);
    if is_never_touch(&exe, "") || helper(pid) {
        return true;
    }
    let raws = raw_windows();
    raws.iter().any(|w| {
        w.visible
            && !w.cloaked
            && winlist::owner(w).0 == pid
            && winlist::is_listed(&raws, w, &image_path, &helper, &title)
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_live_process_has_a_stable_start_time_and_an_exited_one_has_none() {
        let me = std::process::id();
        let t = start_time(me).expect("own start time");
        assert_eq!(start_time(me), Some(t), "the same instance answers the same time");
        assert!(image_path(me).unwrap().to_ascii_lowercase().ends_with(".exe"));

        let mut child = std::process::Command::new("cmd")
            .args(["/C", "exit 0"])
            .spawn()
            .unwrap();
        let pid = child.id();
        child.wait().unwrap();
        // `child` still holds its handle, so the pid cannot be reused yet:
        // the exited process must answer None anyway. (From public #75.)
        assert_eq!(start_time(pid), None);
        assert_eq!(start_time(0), None);
    }

    #[test]
    fn an_ordinary_window_is_its_own_owner() {
        for w in raw_windows()
            .into_iter()
            .filter(|w| w.class != winlist::FRAME_HOST_CLASS)
            .take(20)
        {
            assert_eq!(owner_of(hwnd(w.hwnd)), (w.pid, w.hwnd));
        }
    }
}
