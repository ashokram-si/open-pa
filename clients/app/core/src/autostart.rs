//! Launch at login on Windows: the per-user Run key. Only the app's own path is written, quoted; nothing is run here.

use std::path::{Path, PathBuf};

pub trait Autostart: Send + Sync {
    fn enable(&self, exe: &Path) -> Result<(), String>;
    fn disable(&self) -> Result<(), String>;
    fn is_enabled(&self) -> bool;
}

/// Windows: `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`, through `reg.exe`.
/// Unverified: never run on Windows.
pub struct RegAutostart;

const RUN_KEY: &str = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run";

/// The arguments of `reg add` for `exe`: the path in quotes, as one value.
pub fn reg_add_args(exe: &Path) -> Result<Vec<String>, String> {
    let p = exe.to_str().ok_or("the app path is not text")?;
    if p.chars().any(|c| c.is_control() || c == '"') {
        return Err("the app path has characters that cannot be quoted".into());
    }
    Ok(["add", RUN_KEY, "/v", "Open PA", "/t", "REG_SZ", "/d"]
        .iter()
        .map(|s| s.to_string())
        .chain([format!("\"{p}\""), "/f".into()])
        .collect())
}

/// reg.exe by its full path: a bare name could be looked up in the folder the
/// app was started from.
fn reg_path(get: &dyn Fn(&str) -> Option<String>) -> PathBuf {
    let root = get("SystemRoot").filter(|r| Path::new(r).is_absolute() || r.contains(":\\"));
    PathBuf::from(format!(
        r"{}\System32\reg.exe",
        root.as_deref().unwrap_or(r"C:\Windows")
    ))
}

fn reg() -> std::process::Command {
    let mut cmd = std::process::Command::new(reg_path(&|k| std::env::var(k).ok()));
    crate::quiet(&mut cmd);
    cmd
}

impl Autostart for RegAutostart {
    fn enable(&self, exe: &Path) -> Result<(), String> {
        let status = reg().args(reg_add_args(exe)?).status().map_err(|e| e.to_string())?;
        if status.success() {
            Ok(())
        } else {
            Err("could not write the Run key".into())
        }
    }
    fn disable(&self) -> Result<(), String> {
        // Deleting a value that is not there fails; that is the state we want.
        let _ = reg().args(["delete", RUN_KEY, "/v", "Open PA", "/f"]).status();
        Ok(())
    }
    fn is_enabled(&self) -> bool {
        reg()
            .args(["query", RUN_KEY, "/v", "Open PA"])
            .output()
            .map(|o| o.status.success())
            .unwrap_or(false)
    }
}

/// The platform's autostart, None where there is none (macOS uses the Swift app).
pub fn system_autostart() -> Option<Box<dyn Autostart>> {
    #[cfg(windows)]
    {
        Some(Box::new(RegAutostart))
    }
    #[cfg(not(windows))]
    {
        None
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reg_runs_from_the_system_folder_only() {
        let at = |v: Option<&str>| reg_path(&|_| v.map(str::to_string)).to_string_lossy().into_owned();
        assert_eq!(at(Some(r"D:\Win")), r"D:\Win\System32\reg.exe");
        assert_eq!(at(None), r"C:\Windows\System32\reg.exe");
        assert_eq!(at(Some("evil")), r"C:\Windows\System32\reg.exe");
    }

    #[test]
    fn the_registry_value_is_the_quoted_path() {
        let a = reg_add_args(Path::new(r"C:\Program Files\Open PA\bin\openpa-app.exe")).unwrap();
        assert_eq!(a[7], r#""C:\Program Files\Open PA\bin\openpa-app.exe""#);
        assert!(reg_add_args(Path::new("C:\\a\"b.exe")).is_err());
    }
}
