//! One running app per Windows session. The first start holds a named mutex;
//! a later one signals a named event, which makes the first show its window,
//! and then ends. The names carry no data and are local to the user's session.

use windows::Win32::Foundation::{CloseHandle, ERROR_ALREADY_EXISTS, GetLastError, HANDLE, WAIT_OBJECT_0};
use windows::Win32::System::Threading::{CreateEventW, CreateMutexW, INFINITE, SetEvent, WaitForSingleObject};
use windows::Win32::UI::WindowsAndMessaging::{ASFW_ANY, AllowSetForegroundWindow};
use windows::core::HSTRING;

/// Held while this is the running app; Windows frees it when the process ends.
pub struct Instance {
    mutex: HANDLE,
    event: HANDLE,
}

// SAFETY: kernel handles, valid on every thread of the process.
unsafe impl Send for Instance {}
unsafe impl Sync for Instance {}

impl Instance {
    /// None: another one runs already, and it was asked to show itself.
    pub fn first(name: &str) -> Result<Option<Instance>, String> {
        let err = |e: windows::core::Error| format!("single instance: {e}");
        // SAFETY: named kernel objects with default security; both handles are owned here.
        unsafe {
            let event = CreateEventW(None, false, false, &HSTRING::from(format!("Local\\{name}.show"))).map_err(err)?;
            let made = CreateMutexW(None, false, &HSTRING::from(format!("Local\\{name}")));
            let taken = GetLastError() == ERROR_ALREADY_EXISTS;
            let mutex = made.inspect_err(|_| drop(CloseHandle(event))).map_err(err)?;
            if !taken {
                return Ok(Some(Instance { mutex, event }));
            }
            // This start has the user's attention; let the running one come forward.
            let _ = AllowSetForegroundWindow(ASFW_ANY);
            let told = SetEvent(event);
            let _ = CloseHandle(mutex);
            let _ = CloseHandle(event);
            told.map_err(err)?;
            Ok(None)
        }
    }

    /// Blocks until another start asks this one to show itself. False: it cannot be waited on.
    pub fn asked(&self) -> bool {
        // SAFETY: an event handle this struct owns.
        unsafe { WaitForSingleObject(self.event, INFINITE) == WAIT_OBJECT_0 }
    }
}

impl Drop for Instance {
    fn drop(&mut self) {
        // SAFETY: both handles were created above and are closed once.
        unsafe {
            let _ = CloseHandle(self.mutex);
            let _ = CloseHandle(self.event);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Runs on Windows only.
    #[test]
    fn the_second_start_wakes_the_first() {
        let name = format!("OpenPA.test.{}", std::process::id());
        let first = Instance::first(&name).unwrap().unwrap();
        assert!(Instance::first(&name).unwrap().is_none());
        assert!(first.asked());
        drop(first);
        assert!(Instance::first(&name).unwrap().is_some());
    }
}
