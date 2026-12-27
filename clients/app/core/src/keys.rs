//! Provider keys in the OS credential store (Windows Credential Manager; the
//! Keychain on macOS), the same service and account scheme as the macOS app:
//! service `io.github.ashokram-si.openpa`, account = the env var name the brain reads.
//!
//! Rules: a key is written by the UI and then never read back into the UI
//! (only "is set" is). The only reader is [`KeyStore::brain_env`], which
//! builds the environment of the brain this app starts. Values are never
//! logged: [`Secret`] prints as `<redacted>`.

use std::collections::{BTreeMap, BTreeSet};
use std::sync::{Arc, Mutex};

pub const SERVICE: &str = "io.github.ashokram-si.openpa";

/// The env var names the brain reads keys from (`openpa.cli`).
pub const KEY_NAMES: &[&str] = &[
    "OPENROUTER_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "DEEPSEEK_API_KEY",
    "AI_GATEWAY_API_KEY",
    "OPENAI_COMPATIBLE_API_KEY",
    "OLLAMA_API_KEY",
    "NVIDIA_API_KEY",
];

/// The key variables this program itself was started with. The brain gets only
/// the keys the user saved and allowed, never one that happens to be in the shell.
pub fn inherited() -> Vec<std::ffi::OsString> {
    std::env::vars_os()
        .map(|(k, _)| k)
        .filter(|k| {
            let name = k.to_string_lossy().to_ascii_uppercase();
            name.ends_with("_API_KEY") || name == APP_KEYS_ENV
        })
        .collect()
}

/// Names the brain is told about (`OPENPA_APP_KEYS`), never values.
pub const APP_KEYS_ENV: &str = "OPENPA_APP_KEYS";

#[derive(Clone, PartialEq, Eq)]
pub struct Secret(String);

impl Secret {
    pub fn new(v: impl Into<String>) -> Self {
        Secret(v.into())
    }
    pub fn expose(&self) -> &str {
        &self.0
    }
}

impl std::fmt::Debug for Secret {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str("<redacted>")
    }
}

impl std::fmt::Display for Secret {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str("<redacted>")
    }
}

/// Where keys live. Errors carry no key material.
pub trait Backing: Send + Sync {
    fn get(&self, name: &str) -> Result<Option<Secret>, String>;
    fn set(&self, name: &str, value: &Secret) -> Result<(), String>;
    fn delete(&self, name: &str) -> Result<(), String>;
}

/// The OS store through the `keyring` crate.
pub struct OsBacking;

impl OsBacking {
    fn entry(name: &str) -> Result<keyring::Entry, String> {
        keyring::Entry::new(SERVICE, name).map_err(|e| format!("credential store: {e}"))
    }
}

impl Backing for OsBacking {
    fn get(&self, name: &str) -> Result<Option<Secret>, String> {
        match Self::entry(name)?.get_password() {
            Ok(v) => Ok(Some(Secret::new(v))),
            Err(keyring::Error::NoEntry) => Ok(None),
            Err(e) => Err(format!("credential store: {e}")),
        }
    }
    fn set(&self, name: &str, value: &Secret) -> Result<(), String> {
        Self::entry(name)?
            .set_password(value.expose())
            .map_err(|e| format!("credential store: {e}"))
    }
    fn delete(&self, name: &str) -> Result<(), String> {
        match Self::entry(name)?.delete_credential() {
            Ok(()) | Err(keyring::Error::NoEntry) => Ok(()),
            Err(e) => Err(format!("credential store: {e}")),
        }
    }
}

/// In memory, for tests and `--fake` runs. Never touches the OS store.
#[derive(Default)]
pub struct MemoryBacking(Mutex<BTreeMap<String, Secret>>);

impl Backing for MemoryBacking {
    fn get(&self, name: &str) -> Result<Option<Secret>, String> {
        Ok(self.0.lock().unwrap().get(name).cloned())
    }
    fn set(&self, name: &str, value: &Secret) -> Result<(), String> {
        self.0.lock().unwrap().insert(name.to_string(), value.clone());
        Ok(())
    }
    fn delete(&self, name: &str) -> Result<(), String> {
        self.0.lock().unwrap().remove(name);
        Ok(())
    }
}

#[derive(Clone)]
pub struct KeyStore {
    backing: Arc<dyn Backing>,
}

impl KeyStore {
    pub fn new(backing: Arc<dyn Backing>) -> Self {
        KeyStore { backing }
    }
    pub fn os() -> Self {
        Self::new(Arc::new(OsBacking))
    }
    pub fn memory() -> Self {
        Self::new(Arc::new(MemoryBacking::default()))
    }

    fn check(name: &str) -> Result<(), String> {
        if KEY_NAMES.contains(&name) {
            Ok(())
        } else {
            Err(format!("unknown key name {name}"))
        }
    }

    pub fn set(&self, name: &str, value: &str) -> Result<(), String> {
        Self::check(name)?;
        let value = value.trim();
        if value.is_empty() {
            return Err("empty key".into());
        }
        if value.chars().any(|c| c.is_control()) {
            return Err("a key has no control characters".into());
        }
        self.backing.set(name, &Secret::new(value))
    }

    pub fn remove(&self, name: &str) -> Result<(), String> {
        Self::check(name)?;
        self.backing.delete(name)
    }

    /// Which known keys are set. Names only.
    pub fn status(&self) -> Result<BTreeMap<String, bool>, String> {
        KEY_NAMES
            .iter()
            .map(|n| Ok((n.to_string(), self.backing.get(n)?.is_some())))
            .collect()
    }

    /// The names of the keys that are set.
    pub fn saved(&self) -> Result<BTreeSet<&'static str>, String> {
        let status = self.status()?;
        Ok(KEY_NAMES
            .iter()
            .copied()
            .filter(|n| status.get(*n) == Some(&true))
            .collect())
    }

    /// The environment for the brain this app starts: each stored key of
    /// `allowed` ([`crate::ai::key_accounts`]), and `OPENPA_APP_KEYS` with the
    /// names only. The one place values leave.
    pub fn brain_env(&self, allowed: &BTreeSet<&'static str>) -> Result<Vec<(String, Secret)>, String> {
        let mut env = Vec::new();
        let mut names = Vec::new();
        for n in KEY_NAMES.iter().filter(|n| allowed.contains(*n)) {
            if let Some(v) = self.backing.get(n)? {
                env.push((n.to_string(), v));
                names.push(*n);
            }
        }
        env.push((APP_KEYS_ENV.to_string(), Secret::new(names.join(","))));
        Ok(env)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn keys_go_out_only_as_brain_environment() {
        let s = KeyStore::memory();
        assert!(s.status().unwrap().values().all(|set| !set));
        s.set("OPENAI_API_KEY", "  <OPENAI_KEY>\n").unwrap();
        assert!(s.status().unwrap()["OPENAI_API_KEY"]);
        s.set("GEMINI_API_KEY", "<GEMINI_KEY>").unwrap();
        let allowed = BTreeSet::from(["OPENAI_API_KEY", "ANTHROPIC_API_KEY"]);
        let env = s.brain_env(&allowed).unwrap();
        assert!(
            !env.iter().any(|(_, v)| v.expose() == "<GEMINI_KEY>"),
            "not allowed: it stays"
        );
        assert_eq!(s.saved().unwrap(), BTreeSet::from(["OPENAI_API_KEY", "GEMINI_API_KEY"]));
        let get = |k: &str| env.iter().find(|(n, _)| n == k).map(|(_, v)| v.expose().to_string());
        assert_eq!(get("OPENAI_API_KEY").as_deref(), Some("<OPENAI_KEY>"));
        assert_eq!(get(APP_KEYS_ENV).as_deref(), Some("OPENAI_API_KEY"));
        s.remove("OPENAI_API_KEY").unwrap();
        assert_eq!(s.brain_env(&allowed).unwrap().len(), 1, "only the names variable");
    }

    #[test]
    fn unknown_or_bad_values_are_refused() {
        let s = KeyStore::memory();
        assert!(s.set("PATH", "x").is_err());
        assert!(s.set("OPENAI_API_KEY", "   ").is_err());
        assert!(s.set("OPENAI_API_KEY", "a\nb").is_err());
        assert!(s.remove("HOME").is_err());
    }

    #[test]
    fn secrets_never_print() {
        let s = Secret::new("<SECRET_VALUE>");
        assert_eq!(format!("{s:?} {s}"), "<redacted> <redacted>");
        let env = vec![("K".to_string(), s)];
        assert!(!format!("{env:?}").contains("SECRET_VALUE"));
    }
}
