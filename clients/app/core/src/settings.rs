//! Settings the app keeps between runs: a JSON file in the app's config
//! folder, written atomically (owner-only on Unix). Nothing secret lives here:
//! keys are in the OS credential store.

use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};

use serde::{Deserialize, Serialize};

use crate::models;

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Settings {
    /// "" = follow the OS language, else a code of `i18n::Lang`.
    pub language: String,
    pub onboarded: bool,
    /// The onboarding page left on, so a first run that is closed resumes.
    pub onboarding_step: String,
    /// The one AI an earlier version was set to, until it has moved to the
    /// user's AI list ([`crate::ai::migration`]). Then empty.
    #[serde(skip_serializing_if = "String::is_empty")]
    pub provider: String,
    #[serde(skip_serializing_if = "String::is_empty")]
    pub model: String,
    pub default_mode: String,
    /// Talk shortcut, "ctrl+space".
    pub talk_shortcut: String,
    /// Shows what the last task changed, to undo it. "" = off.
    pub undo_shortcut: String,
    /// Spoken replies (off: answers are written on screen).
    pub voice_on: bool,
    pub voice_rate: f64,
    /// Speech-to-text: "" = the brain's default, a local model id, or "whisper-local".
    pub stt: String,
    pub stt_language: String,
    /// Names and words speech gets wrong, with commas between.
    pub stt_words: String,
    pub auto_start_brain: bool,
    pub launch_at_login: bool,
    /// A Windows notification when a task ends or waits while the user is away.
    pub away_notices: bool,
    /// The user pressed "I understand" on what is sent. Needed before the first
    /// screen, also when everything stays on this computer. Each company gets
    /// its own yes, by name, in the AI list; the brain keeps and checks those.
    pub consent_given: bool,
    /// Private mode scope remembered from the last use.
    pub private_app: String,
    /// Input device by name; "" = the system default (Windows only).
    pub mic_device: String,
    /// "Allow Drive mode": Drive uses the real pointer and keyboard. Off by
    /// default; only the user's explicit action in Settings turns it on.
    pub drive_consent: bool,
    /// Apps the user added to the ones Open PA never touches, by the name in
    /// the app list. Password managers and Open PA itself are always on it.
    pub never_touch: Vec<String>,
    /// Ask GitHub once a day whether there is a new version. Off until the
    /// user turns it on; it only shows the page's address.
    pub tell_new_version: bool,
    /// The new version the user already put away with Later.
    pub version_seen: String,
}

impl Default for Settings {
    fn default() -> Self {
        Settings {
            language: String::new(),
            onboarded: false,
            onboarding_step: "demo".into(),
            provider: String::new(),
            model: String::new(),
            default_mode: "dry-run".into(),
            talk_shortcut: "ctrl+space".into(),
            undo_shortcut: crate::hotkey::DEFAULT_UNDO.into(),
            voice_on: false,
            voice_rate: 0.5,
            stt: String::new(),
            stt_language: String::new(),
            stt_words: String::new(),
            auto_start_brain: true,
            launch_at_login: false,
            away_notices: false,
            consent_given: false,
            private_app: String::new(),
            mic_device: String::new(),
            drive_consent: false,
            never_touch: Vec::new(),
            tell_new_version: false,
            version_seen: String::new(),
        }
    }
}

impl Settings {
    /// A change from the settings page: these settings with the keys of
    /// `patch` replaced. Unknown keys are refused, and so are the ones the
    /// page may not write: consent comes only from the disclosure's own button
    /// (`accept_consent`), and Drive cannot be allowed where it is not available.
    pub fn patched(&self, patch: serde_json::Value, drive_available: bool) -> Result<Settings, String> {
        let serde_json::Value::Object(patch) = patch else {
            return Err("a settings change is an object".into());
        };
        let mut current = serde_json::to_value(self).map_err(|e| e.to_string())?;
        let obj = current.as_object_mut().ok_or("settings are an object")?;
        for (k, v) in patch {
            if !obj.contains_key(&k) {
                return Err(format!("unknown setting {k}"));
            }
            if ["provider", "model"].contains(&k.as_str()) {
                return Err("the AI is chosen in the AI list".into());
            }
            if k == "consent_given" {
                return Err("consent_given is set only by accepting the disclosure".into());
            }
            if k == "drive_consent" && v != serde_json::Value::Bool(false) && !drive_available {
                return Err("Drive mode is not available in this version".into());
            }
            obj.insert(k, v);
        }
        serde_json::from_value(current).map_err(|e| format!("bad setting: {e}"))
    }

    /// Refuse values that could do harm later (a flag in a command line, a
    /// path in a name) and clamp numbers. Run on every write and every read.
    pub fn validate(&mut self) -> Result<(), String> {
        if !self.language.is_empty() && crate::i18n::Lang::from_code(&self.language).is_none() {
            return Err("this language is not one Open PA has".into());
        }
        // Only moved to the AI list; the brain checks it there.
        if self.provider.len() > 40 || self.model.chars().count() > 200 {
            (self.provider, self.model) = Default::default();
        }
        if !["dry-run", "background", "guide"].contains(&self.default_mode.as_str()) {
            return Err("default mode is dry-run, background or guide".into());
        }
        if crate::hotkey::Shortcut::parse(&self.talk_shortcut).is_none() {
            return Err("unknown talk shortcut".into());
        }
        if let Some(why) = crate::hotkey::undo_problem(&self.undo_shortcut, &self.talk_shortcut) {
            return Err(why.into());
        }
        self.voice_rate = self.voice_rate.clamp(0.1, 1.0);
        let stt_ok = self.stt.is_empty()
            || self.stt == models::WHISPER_LOCAL
            || models::SPEECH_MODELS.contains(&self.stt.as_str());
        if !stt_ok {
            return Err("unknown speech-to-text".into());
        }
        if !models::STT_LANGUAGES.contains(&self.stt_language.as_str()) {
            return Err("unknown speech language".into());
        }
        if self.stt_words.chars().count() > 1000 || self.stt_words.chars().any(char::is_control) {
            return Err("the list of words is too long".into());
        }
        if self.mic_device.chars().count() > 200 || self.mic_device.chars().any(char::is_control) {
            return Err("bad microphone name".into());
        }
        if self.private_app.chars().count() > 100 || self.private_app.chars().any(char::is_control) {
            return Err("bad app name".into());
        }
        if !self.version_seen.is_empty() && crate::brain_cli::version_numbers(&self.version_seen).is_none() {
            self.version_seen.clear();
        }
        if self.never_touch.len() > 100
            || self
                .never_touch
                .iter()
                .any(|a| a.trim().is_empty() || a.chars().count() > 100 || a.chars().any(char::is_control))
        {
            return Err("bad name in the list of apps never touched".into());
        }
        if !["demo", "agent", "share", "permissions", "voice", "practice", "done"]
            .contains(&self.onboarding_step.as_str())
        {
            self.onboarding_step = "demo".into();
        }
        Ok(())
    }

    /// Extra `serve` arguments for the brain: the user's AI list, the speech
    /// model and language. Built only from validated values. `fake`: the
    /// scripted model of a `--fake` run instead of the list.
    pub fn brain_args(&self, fake: bool) -> Vec<String> {
        let mut out = if fake {
            vec!["--provider".to_string(), "fake:demo".to_string()]
        } else {
            vec!["--app-provider".to_string(), crate::ai::SPEC.to_string()]
        };
        if !self.stt.is_empty() {
            out.extend(["--stt".to_string(), self.stt.clone()]);
        }
        if !self.stt_language.is_empty() {
            out.extend(["--stt-language".to_string(), self.stt_language.clone()]);
        }
        out
    }

    /// What the brain gets besides its keys. Not an argument: other accounts
    /// on this computer can read those, and these can be names of people.
    pub fn brain_env(&self) -> Vec<(String, crate::keys::Secret)> {
        let words = self.stt_words.trim();
        (!words.is_empty())
            .then(|| ("OPENPA_STT_WORDS".to_string(), crate::keys::Secret::new(words)))
            .into_iter()
            .collect()
    }

    /// Whether voice stays on this computer (a local speech model or Whisper on loopback).
    pub fn voice_local(&self) -> bool {
        self.stt == models::WHISPER_LOCAL || models::SPEECH_MODELS.contains(&self.stt.as_str())
    }
}

#[derive(Clone)]
pub struct SettingsStore {
    path: Option<PathBuf>,
    value: Arc<Mutex<Settings>>,
    /// The saved list of apps never touched can't be read: every app counts
    /// as listed, and the file is left as it is, until `start_new_list`.
    unread: Arc<AtomicBool>,
}

impl SettingsStore {
    /// In memory only (`--fake` runs and tests).
    pub fn memory() -> Self {
        SettingsStore {
            path: None,
            value: Arc::default(),
            unread: Arc::default(),
        }
    }

    /// `dir/settings.json`; a missing file gives the defaults. So does a
    /// damaged one, but no app leaves the list for that: when it can't be
    /// told which apps are on it, it is `unread`.
    pub fn open(dir: &Path) -> Self {
        let path = dir.join("settings.json");
        let saved = match std::fs::read(&path) {
            Ok(bytes) => serde_json::from_slice::<serde_json::Value>(&bytes)
                .ok()
                .filter(serde_json::Value::is_object),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Some(serde_json::json!({})),
            Err(_) => None,
        };
        let whole = saved.clone().and_then(|v| serde_json::from_value::<Settings>(v).ok());
        let whole = whole.and_then(|mut s| {
            // The one an update brings must not cost the user the other settings.
            if crate::hotkey::undo_problem(&s.undo_shortcut, &s.talk_shortcut).is_some() {
                s.undo_shortcut.clear();
            }
            s.validate().is_ok().then_some(s)
        });
        let s = whole.or_else(|| {
            let list = match saved.as_ref()?.as_object()?.get("never_touch") {
                Some(list) => serde_json::from_value(list.clone()).ok()?,
                None => Vec::new(),
            };
            let mut kept = Settings {
                never_touch: list,
                ..Settings::default()
            };
            kept.validate().is_ok().then_some(kept)
        });
        let unread = s.is_none();
        let s = s.unwrap_or_default();
        openpa_client_core::privacy::set_never_touch(&s.never_touch);
        openpa_client_core::privacy::set_never_touch_unread(unread);
        SettingsStore {
            path: Some(path),
            value: Arc::new(Mutex::new(s)),
            unread: Arc::new(AtomicBool::new(unread)),
        }
    }

    /// The list of apps never touched can't be read.
    pub fn list_unread(&self) -> bool {
        self.unread.load(Ordering::SeqCst)
    }

    /// The user starts a new list. The file that can't be read is kept under
    /// another name; the settings in use are saved again.
    pub fn start_new_list(&self) -> Result<(), String> {
        if !self.list_unread() {
            return Ok(());
        }
        if let Some(path) = &self.path {
            let aside = (1..)
                .map(|n| path.with_file_name(format!("settings-unread-{n}.json")))
                .find(|p| !p.exists())
                .expect("a free name");
            std::fs::rename(path, aside).map_err(|e| format!("cannot put the old settings aside: {e}"))?;
        }
        self.unread.store(false, Ordering::SeqCst);
        openpa_client_core::privacy::set_never_touch_unread(false);
        self.update(|s| s.never_touch.clear()).map(|_| ())
    }

    pub fn get(&self) -> Settings {
        self.value.lock().unwrap().clone()
    }

    /// Change and save. A change that does not validate is refused and nothing
    /// is written. While the list is unread a change counts, but isn't saved.
    pub fn update(&self, f: impl FnOnce(&mut Settings)) -> Result<Settings, String> {
        let mut guard = self.value.lock().unwrap();
        let mut next = guard.clone();
        f(&mut next);
        next.validate()?;
        if let Some(path) = &self.path
            && !self.list_unread()
        {
            write_private(path, &serde_json::to_vec_pretty(&next).map_err(|e| e.to_string())?)?;
        }
        openpa_client_core::privacy::set_never_touch(&next.never_touch);
        *guard = next.clone();
        Ok(next)
    }
}

/// Write `bytes` to `path` through a temp file, owner-only on Unix.
pub fn write_private(path: &Path, bytes: &[u8]) -> Result<(), String> {
    use std::io::Write;
    if let Some(dir) = path.parent() {
        std::fs::create_dir_all(dir).map_err(|e| format!("cannot create {}: {e}", dir.display()))?;
    }
    let tmp = path.with_extension("tmp");
    let mut opts = std::fs::OpenOptions::new();
    opts.write(true).create(true).truncate(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        opts.mode(0o600);
    }
    let mut f = opts.open(&tmp).map_err(|e| format!("cannot write settings: {e}"))?;
    f.write_all(bytes)
        .and_then(|()| f.sync_all())
        .map_err(|e| format!("cannot write settings: {e}"))?;
    std::fs::rename(&tmp, path).map_err(|e| format!("cannot save settings: {e}"))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn dir(name: &str) -> PathBuf {
        let d = std::env::temp_dir().join(format!("ff-settings-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        d
    }

    #[test]
    fn defaults_are_safe() {
        let s = Settings::default();
        assert_eq!((s.provider.as_str(), s.default_mode.as_str()), ("", "dry-run"));
        assert!(!s.voice_on, "spoken replies are off until turned on");
        assert!(!s.onboarded && s.auto_start_brain && !s.launch_at_login);
        assert!(!s.drive_consent, "Drive is off until the user allows it");
        assert!(!s.tell_new_version, "GitHub is not asked until the user says yes");
        assert!(!s.away_notices);
        assert_eq!(s.talk_shortcut, "ctrl+space");
    }

    #[test]
    fn settings_survive_a_restart_and_the_file_is_private() {
        let d = dir("persist");
        let store = SettingsStore::open(&d);
        store
            .update(|s| {
                s.provider = "openai".into();
                s.voice_on = true;
                s.stt_language = "nl".into();
            })
            .unwrap();
        let again = SettingsStore::open(&d).get();
        assert_eq!(
            (again.provider.as_str(), again.voice_on, again.stt_language.as_str()),
            ("openai", true, "nl")
        );
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            let mode = std::fs::metadata(d.join("settings.json")).unwrap().permissions().mode();
            assert_eq!(mode & 0o777, 0o600);
        }
        std::fs::remove_dir_all(&d).unwrap();
    }

    #[test]
    fn the_new_undo_shortcut_never_costs_the_user_their_settings() {
        let d = dir("undo-key");
        std::fs::create_dir_all(&d).unwrap();
        let old = r#"{"talk_shortcut": "ctrl+alt+shift+backspace", "consent_given": true}"#;
        std::fs::write(d.join("settings.json"), old).unwrap();
        let s = SettingsStore::open(&d).get();
        assert_eq!((s.undo_shortcut.as_str(), s.consent_given), ("", true));
        assert_eq!(s.talk_shortcut, "ctrl+alt+shift+backspace");
        std::fs::remove_dir_all(&d).unwrap();
    }

    #[test]
    fn a_bad_change_is_refused_and_not_written() {
        let d = dir("bad");
        let store = SettingsStore::open(&d);
        for f in [
            (|s: &mut Settings| s.language = "fr".into()) as fn(&mut Settings),
            |s| s.stt = "whisper:../../x".into(),
            |s| s.stt_language = "--x".into(),
            |s| s.mic_device = "mic\nname".into(),
            |s| s.stt_words = "Priya\u{0}".into(),
            |s| s.stt_words = "x".repeat(1001),
            |s| s.talk_shortcut = "banana".into(),
            |s| s.undo_shortcut = "shift+a".into(),
            |s| s.talk_shortcut = s.undo_shortcut.clone(),
            |s| s.default_mode = "drive".into(),
        ] {
            assert!(store.update(f).is_err());
        }
        assert!(!d.join("settings.json").exists());
        assert_eq!(store.get(), Settings::default());
    }

    #[test]
    fn the_settings_page_cannot_give_consent_or_unlock_drive() {
        use serde_json::json;
        let s = Settings {
            provider: "local".into(),
            ..Default::default()
        };
        for bad in [
            json!({"consent_given": true}),
            json!({"provider": "openai"}),
            json!({"drive_consent": true}),
            json!({"nope": 1}),
            json!([]),
        ] {
            assert!(s.patched(bad.clone(), false).is_err(), "{bad}");
        }
        assert!(!s.patched(json!({"drive_consent": false}), false).unwrap().drive_consent);
        assert!(s.patched(json!({"drive_consent": true}), true).unwrap().drive_consent);
        assert!(s.patched(json!({"voice_on": true}), false).unwrap().voice_on);
    }

    // A file that can't be read is tested in tests/never_touch.rs: opening one
    // blocks every app in the whole program, also in the tests beside it.

    #[test]
    fn the_words_reach_the_brain_and_never_its_arguments() {
        let mut s = Settings::default();
        assert!(s.brain_env().is_empty());
        s.stt_words = " Priya, Kubernetes ".into();
        s.validate().unwrap();
        let env = s.brain_env();
        assert_eq!(
            (env[0].0.as_str(), env[0].1.expose()),
            ("OPENPA_STT_WORDS", "Priya, Kubernetes")
        );
        assert!(!s.brain_args(false).join(" ").contains("Priya"));
    }

    #[test]
    fn the_brain_always_gets_the_ai_list_never_one_ai() {
        let mut s = Settings {
            provider: "openai".into(),
            model: "--evil".into(),
            stt: "parakeet:v3".into(),
            stt_language: "nl".into(),
            ..Default::default()
        };
        s.validate().unwrap();
        assert_eq!(
            s.brain_args(false),
            [
                "--app-provider",
                "routes:",
                "--stt",
                "parakeet:v3",
                "--stt-language",
                "nl"
            ]
        );
        assert_eq!(Settings::default().brain_args(false), ["--app-provider", "routes:"]);
        assert_eq!(Settings::default().brain_args(true), ["--provider", "fake:demo"]);
        assert!(s.voice_local());
    }

    #[test]
    fn a_file_of_an_earlier_version_keeps_its_choice_until_it_moved() {
        let d = dir("earlier");
        std::fs::create_dir_all(&d).unwrap();
        std::fs::write(
            d.join("settings.json"),
            r#"{"provider":"openai","model":"gpt-6-sol","consent_given":true,"consent_recipients":["OpenAI"]}"#,
        )
        .unwrap();
        let store = SettingsStore::open(&d);
        let s = store.get();
        assert_eq!((s.provider.as_str(), s.model.as_str()), ("openai", "gpt-6-sol"));
        store.update(|s| (s.provider, s.model) = Default::default()).unwrap();
        let text = std::fs::read_to_string(d.join("settings.json")).unwrap();
        assert!(!text.contains("provider") && !text.contains("recipients"), "{text}");
        std::fs::remove_dir_all(&d).unwrap();
    }
}
