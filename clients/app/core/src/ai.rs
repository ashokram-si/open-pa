//! The user's AI list on the app's side (protocol/README.md, "AI providers";
//! the Swift app's `AIList` and `AISettings`). The brain keeps the list, the
//! consent, the limits and the counts. The app shows them, keeps the keys in
//! the credential store and decides which keys its brain gets.

use std::collections::{BTreeMap, BTreeSet};
use std::path::{Path, PathBuf};
use std::sync::Mutex;

use openpa_client_core::protocol::brain::{OllamaPull, ProvidersCheck, ProvidersConsent, ProvidersSet};
use openpa_client_core::protocol::ev;
use openpa_client_core::protocol::providers::{AiRoute, OllamaProgress, ProvidersChecked, ProvidersState};
use openpa_client_core::settings_link::LinkEvent;
use serde::Serialize;
use serde_json::{Value, json};

use crate::keys::KEY_NAMES;

/// What the brain is always started with: the user's list, never one AI by
/// name, so that consent and limits always apply.
pub const SPEC: &str = "routes:";

/// One AI the app can explain and take a key for.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
pub struct Info {
    pub id: &'static str,
    /// Credential-store account = the brain's environment variable.
    pub key: Option<&'static str>,
    /// Where a key is made, shown as text.
    pub key_page: Option<&'static str>,
}

const fn ai(id: &'static str, key: Option<&'static str>, key_page: Option<&'static str>) -> Info {
    Info { id, key, key_page }
}

/// As `AIList.known` in the Swift app.
pub const KNOWN: &[Info] = &[
    ai(
        "openrouter",
        Some("OPENROUTER_API_KEY"),
        Some("https://openrouter.ai/settings/keys"),
    ),
    ai("codex", None, None),
    ai("ollama", None, None),
    ai(
        "openai",
        Some("OPENAI_API_KEY"),
        Some("https://platform.openai.com/api-keys"),
    ),
    ai(
        "anthropic",
        Some("ANTHROPIC_API_KEY"),
        Some("https://console.anthropic.com/settings/keys"),
    ),
    ai(
        "gemini",
        Some("GEMINI_API_KEY"),
        Some("https://aistudio.google.com/apikey"),
    ),
    ai(
        "deepseek",
        Some("DEEPSEEK_API_KEY"),
        Some("https://platform.deepseek.com/api_keys"),
    ),
    ai(
        "vercel",
        Some("AI_GATEWAY_API_KEY"),
        Some("https://vercel.com/docs/ai-gateway"),
    ),
    ai("custom", Some("OPENAI_COMPATIBLE_API_KEY"), None),
    ai("ollama-remote", Some("OLLAMA_API_KEY"), None),
    ai("nvidia", Some("NVIDIA_API_KEY"), Some("https://build.nvidia.com")),
];

pub fn info(id: &str) -> Option<&'static Info> {
    KNOWN.iter().find(|i| i.id == id)
}

/// The AI the next request goes to: the first one that is ready.
pub fn active(list: &ProvidersState) -> Option<&AiRoute> {
    list.routes.iter().find(|r| r.ready)
}

/// The keys the brain gets: one for each AI that is on and allowed. Every
/// other key stays in the credential store. No hosted voice service can be
/// picked in this app, so none gets a key.
pub fn key_accounts(list: Option<&ProvidersState>) -> BTreeSet<&'static str> {
    list.into_iter()
        .flat_map(|l| &l.routes)
        .filter(|r| r.enabled && r.accepted)
        .filter_map(|r| info(&r.id)?.key)
        .filter(|k| KEY_NAMES.contains(k))
        .collect()
}

/// The provider names earlier versions stored, their id in the list and the
/// model that was only a default.
const EARLIER: &[(&str, &str, &str)] = &[
    ("openrouter", "openrouter", "google/gemini-3.1-flash-lite"),
    ("openai", "openai", "gpt-6-luna"),
    ("anthropic", "anthropic", "claude-haiku-5-5"),
    ("gemini", "gemini", "gemini-3.1-flash-lite"),
    ("deepseek", "deepseek", "deepseek-flash"),
    ("local", "ollama", "qwen2.5vl:7b"),
    ("chatgpt", "codex", "default"),
];

/// Turns an earlier version's choice into changes of the list: that AI on,
/// first, with the model the user typed. Never a consent or a limit: the user
/// gave neither to this list, so they are asked. Empty when there is nothing to
/// move (the Demo model) or the list already has it.
pub fn migration(provider: &str, model: &str, list: &ProvidersState) -> Vec<Value> {
    let Some((_, id, default)) = EARLIER.iter().find(|(old, ..)| *old == provider) else {
        return vec![];
    };
    let Some(row) = list.routes.iter().find(|r| r.id == *id) else {
        return vec![];
    };
    let typed = Some(model.trim()).filter(|m| !m.is_empty() && m != default);
    let first = list.routes.first().is_some_and(|r| r.id == *id);
    if row.enabled && first && typed.is_none_or(|m| m == row.model) {
        return vec![];
    }
    let mut on = json!({"id": id, "enabled": true});
    if let Some(m) = typed {
        on["model"] = m.into();
    }
    let mut out = vec![on];
    if *id != "openrouter" {
        // The first-run list has it on, and this user picked another.
        out.push(json!({"id": "openrouter", "enabled": false}));
    }
    let rest = list.routes.iter().map(|r| r.id.as_str()).filter(|r| r != id);
    let order: Vec<&str> = std::iter::once(*id).chain(rest).collect();
    out.push(json!({"order": order}));
    out
}

/// What the settings page and the bar show.
#[derive(Debug, Clone, Serialize)]
pub struct AiView {
    /// The brain is ours. Another brain has its own list and keys.
    pub own: bool,
    pub list: Option<ProvidersState>,
    pub checked: BTreeMap<String, ProvidersChecked>,
    pub checking: BTreeSet<String>,
    pub download: Option<OllamaProgress>,
    /// What went wrong last, in plain words.
    pub problem: Option<String>,
    /// Which AIs have a key in the credential store. Never a value.
    pub saved: Vec<&'static str>,
    pub known: &'static [Info],
}

/// A message for the settings connection.
pub type Message = (&'static str, Value);

#[derive(Default)]
struct Inner {
    list: Option<ProvidersState>,
    checked: BTreeMap<String, ProvidersChecked>,
    checking: BTreeSet<String>,
    download: Option<OllamaProgress>,
    problem: Option<String>,
    /// The keys the running brain was started with; None: not our brain.
    given: Option<BTreeSet<&'static str>>,
    /// The brain needs a restart for another reason: a key was replaced, or
    /// its speech settings changed.
    restart: bool,
    /// The list was asked for after a refusal and has not come yet.
    asking: bool,
    moving: bool,
}

/// What to do after an event of the connection.
#[derive(Debug, Default, PartialEq)]
pub struct After {
    pub send: Vec<Message>,
    /// The earlier choice is in the list now: forget it.
    pub moved: bool,
    /// Another AI is in use: earlier exchanges are not carried over to it.
    pub other_ai: bool,
}

pub struct Ai {
    /// The brain's last answer, kept between starts. It holds no key, and it
    /// tells which keys the brain gets before the brain runs.
    path: Option<PathBuf>,
    inner: Mutex<Inner>,
}

impl Ai {
    /// In memory only (`--fake` runs and tests).
    pub fn memory() -> Self {
        Ai {
            path: None,
            inner: Mutex::default(),
        }
    }

    pub fn open(dir: &Path) -> Self {
        let path = dir.join("ai-list.json");
        let list = std::fs::read_to_string(&path)
            .ok()
            .and_then(|t| serde_json::from_str(&t).ok());
        Ai {
            path: Some(path),
            inner: Mutex::new(Inner {
                list,
                ..Inner::default()
            }),
        }
    }

    fn lock(&self) -> std::sync::MutexGuard<'_, Inner> {
        self.inner.lock().unwrap_or_else(|e| e.into_inner())
    }

    pub fn view(&self, saved: &BTreeSet<&'static str>) -> AiView {
        let s = self.lock();
        AiView {
            own: s.given.is_some(),
            list: s.list.clone(),
            checked: s.checked.clone(),
            checking: s.checking.clone(),
            download: s.download.clone(),
            problem: s.problem.clone(),
            saved: KNOWN
                .iter()
                .filter(|i| i.key.is_some_and(|k| saved.contains(k)))
                .map(|i| i.id)
                .collect(),
            known: KNOWN,
        }
    }

    pub fn address(&self, id: &str) -> Option<String> {
        let s = self.lock();
        s.list.as_ref()?.routes.iter().find(|r| r.id == id)?.base_url.clone()
    }

    /// The keys a brain that starts now gets, by name.
    pub fn wanted(&self) -> BTreeSet<&'static str> {
        key_accounts(self.lock().list.as_ref())
    }

    /// A brain is about to be started with the settings as they are now.
    pub fn starting(&self) {
        self.lock().restart = false;
    }

    /// Our brain started with these keys, or (None) it is not our brain.
    pub fn started(&self, given: Option<BTreeSet<&'static str>>) {
        self.lock().given = given;
    }

    pub fn needs_restart(&self) {
        self.lock().restart = true;
    }

    /// A download runs inside the brain: a restart would cut it off.
    pub fn downloading(&self) -> bool {
        self.lock().download.as_ref().is_some_and(|d| d.state == "downloading")
    }

    /// Our brain should be started again: the saved keys it should have are
    /// not the ones it has, or its settings changed.
    pub fn restart_due(&self, saved: &BTreeSet<&'static str>) -> bool {
        let s = self.lock();
        let Some(given) = &s.given else { return false };
        let wanted: BTreeSet<_> = key_accounts(s.list.as_ref()).intersection(saved).copied().collect();
        s.restart || wanted != *given
    }

    /// One message of the connection. `earlier`: the provider and model an
    /// earlier version stored.
    pub fn apply(&self, event: LinkEvent, earlier: (&str, &str)) -> After {
        let mut s = self.lock();
        let mut after = After::default();
        match event {
            LinkEvent::State(list) => {
                let id = |l: &ProvidersState| active(l).map(|r| (r.id.clone(), r.model.clone()));
                after.other_ai = s.list.as_ref().is_some_and(|old| id(old) != id(&list));
                s.asking = false;
                if let (Some(path), Ok(text)) = (&self.path, serde_json::to_vec(&list))
                    && let Err(e) = crate::settings::write_private(path, &text)
                {
                    eprintln!("ai list: {e}");
                }
                if !earlier.0.is_empty() {
                    let moves = migration(earlier.0, earlier.1, &list);
                    after.moved = moves.is_empty();
                    // Once: a refusal is shown, not repeated.
                    if !moves.is_empty() && !s.moving {
                        s.moving = true;
                        after.send = moves.into_iter().map(|m| (ev::PROVIDERS_SET, m)).collect();
                    }
                }
                s.list = Some(list);
            }
            LinkEvent::Checked(c) => {
                s.checking.remove(&c.id);
                s.checked.insert(c.id.clone(), c);
            }
            LinkEvent::Progress(p) => {
                if p.state == "done" {
                    // The new model can be picked now.
                    after.send = vec![
                        (
                            ev::PROVIDERS_SET,
                            json!({"id": "ollama", "enabled": true, "model": p.model}),
                        ),
                        (ev::PROVIDERS_CHECK, json!({"id": "ollama"})),
                    ];
                    s.checking.insert("ollama".into());
                }
                s.download = Some(p);
            }
            LinkEvent::Refused(why) => {
                s.problem = Some(why);
                s.checking.clear();
                if s.download
                    .as_ref()
                    .is_some_and(|d| d.state == "downloading" && d.share.is_none())
                {
                    s.download = None; // it never began
                }
                // What is on screen matches again what the brain has.
                if !std::mem::replace(&mut s.asking, true) {
                    after.send = vec![(ev::PROVIDERS_LIST, json!({}))];
                }
            }
            LinkEvent::Closed(_) => {
                s.checking.clear();
                s.asking = false;
                if s.download.as_ref().is_some_and(|d| d.state == "downloading") {
                    s.download = None;
                }
            }
        }
        after
    }

    // ---- What the user changes. Each gives the message to send.

    pub fn change(&self, change: Value) -> Result<Message, String> {
        let c: ProvidersSet = serde_json::from_value(change.clone()).map_err(|_| "unknown AI setting".to_string())?;
        if let Some(id) = &c.id {
            info(id).ok_or("unknown AI")?;
        }
        self.lock().problem = None;
        // As it came: a `null` clears a setting and must stay apart from a missing one.
        Ok((ev::PROVIDERS_SET, change))
    }

    /// The user read `receiver`, exactly as shown, and pressed Allow. The brain
    /// refuses it when that is no longer who receives the data.
    pub fn allow(&self, id: &str, receiver: &str) -> Message {
        self.lock().problem = None;
        (
            ev::PROVIDERS_CONSENT,
            message(&ProvidersConsent {
                id: id.into(),
                receiver: Some(receiver.into()),
                accept: true,
            }),
        )
    }

    pub fn withdraw(&self, id: &str) -> Message {
        self.lock().problem = None;
        (
            ev::PROVIDERS_CONSENT,
            message(&ProvidersConsent {
                id: id.into(),
                receiver: None,
                accept: false,
            }),
        )
    }

    /// None: that check is still running.
    pub fn check(&self, id: &str, ask: bool) -> Option<Message> {
        let mut s = self.lock();
        s.problem = None;
        info(id)?;
        s.checking.insert(id.to_string()).then(|| {
            (
                ev::PROVIDERS_CHECK,
                message(&ProvidersCheck {
                    id: id.into(),
                    ask: ask.then_some(true),
                }),
            )
        })
    }

    /// Only after the user saw `gb` and pressed Download.
    pub fn download(&self, model: &str, gb: f64) -> Message {
        let mut s = self.lock();
        s.problem = None;
        s.download = Some(OllamaProgress {
            model: model.into(),
            state: "downloading".into(),
            doing: String::new(),
            share: None,
        });
        (
            ev::OLLAMA_PULL,
            message(&OllamaPull {
                model: model.into(),
                agreed_gb: gb,
            }),
        )
    }

    pub fn problem(&self, why: &str) {
        self.lock().problem = Some(why.to_string());
    }
}

fn message(m: &impl Serialize) -> Value {
    serde_json::to_value(m).expect("a message serializes")
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;

    pub(crate) fn route(id: &str, on: bool, accepted: bool) -> Value {
        json!({"id": id, "receiver": format!("{id} Inc"), "kind": "paid", "enabled": on, "ready": on && accepted,
               "status": "ready", "accepted": accepted, "leaves_computer": id != "ollama", "model": "m", "vision": true,
               "needs_key": true, "has_key": false, "requests_today": 0, "requests_per_day": null, "usd_today": 0,
               "usd_per_day": null, "usd_in": null, "usd_out": null, "price_from": null, "base_url": null,
               "tier": null, "region_ok": false, "warning": ""})
    }

    pub(crate) fn list(routes: &[Value]) -> ProvidersState {
        let voice = json!([{"id": "speech:openai", "job": "speech", "receiver": "OpenAI (your voice)", "accepted": true,
                            "in_use": false, "key_env": "OPENAI_API_KEY", "requests_today": 0}]);
        serde_json::from_value(
            json!({"active": true, "routes": routes, "voice": voice, "usual_requests": 6,
                                      "spending_unknown": false}),
        )
        .unwrap()
    }

    #[test]
    fn the_brain_gets_only_the_keys_of_ais_that_are_on_and_allowed() {
        let l = list(&[
            route("openrouter", true, true),
            route("openai", true, false),
            route("anthropic", false, true),
            route("codex", true, true),
        ]);
        let names: Vec<_> = key_accounts(Some(&l)).into_iter().collect();
        assert_eq!(names, ["OPENROUTER_API_KEY"], "OpenAI's voice yes gives no key either");
        assert!(key_accounts(None).is_empty(), "the first start has none");
    }

    #[test]
    fn the_brain_restarts_only_when_its_keys_differ() {
        let ai = Ai::memory();
        let saved = BTreeSet::from(["OPENAI_API_KEY", "GEMINI_API_KEY"]);
        let state = |on, yes| LinkEvent::State(list(&[route("openai", on, yes), route("anthropic", true, true)]));
        ai.apply(state(true, false), ("", ""));
        assert!(!ai.restart_due(&saved), "not our brain");
        ai.started(Some(BTreeSet::new()));
        assert!(
            !ai.restart_due(&saved),
            "Anthropic is allowed but has no key; OpenAI is not allowed"
        );
        ai.apply(state(true, true), ("", ""));
        assert!(ai.restart_due(&saved));
        ai.started(Some(BTreeSet::from(["OPENAI_API_KEY"])));
        assert!(!ai.restart_due(&saved));
        ai.apply(state(true, false), ("", ""));
        assert!(ai.restart_due(&saved), "a yes taken back takes the key away");
        ai.started(Some(BTreeSet::new()));
        ai.needs_restart();
        assert!(ai.restart_due(&saved), "a replaced key");
        ai.starting();
        assert!(!ai.restart_due(&saved));
        ai.needs_restart();
        ai.started(Some(BTreeSet::new()));
        assert!(ai.restart_due(&saved), "changed while it was starting");
    }

    #[test]
    fn an_earlier_choice_moves_once_and_never_as_a_yes() {
        let l = list(&[
            route("openrouter", true, false),
            route("openai", false, false),
            route("ollama", false, true),
        ]);
        let moves = migration("openai", "gpt-6-sol", &l);
        assert_eq!(
            moves,
            [
                json!({"id": "openai", "enabled": true, "model": "gpt-6-sol"}),
                json!({"id": "openrouter", "enabled": false}),
                json!({"order": ["openai", "openrouter", "ollama"]}),
            ]
        );
        assert_eq!(
            migration("local", "qwen2.5vl:7b", &l)[0],
            json!({"id": "ollama", "enabled": true})
        );
        assert!(migration("demo", "", &l).is_empty());
        assert!(migration("openrouter", "", &l).is_empty(), "the list has it already");

        let ai = Ai::memory();
        let first = ai.apply(LinkEvent::State(l.clone()), ("openai", ""));
        assert_eq!((first.send.len(), first.moved), (3, false));
        let again = ai.apply(LinkEvent::State(l), ("openai", ""));
        assert_eq!((again.send.len(), again.moved), (0, false), "asked once, not in a loop");
        let done = list(&[route("openai", true, false)]);
        assert!(ai.apply(LinkEvent::State(done), ("openai", "")).moved);
    }

    #[test]
    fn a_refusal_is_shown_and_the_list_asked_for_once() {
        let ai = Ai::memory();
        assert_eq!(ai.check("codex", false).unwrap().1, json!({"id": "codex"}));
        assert_eq!(
            ai.check("openai", true).unwrap().1,
            json!({"id": "openai", "ask": true})
        );
        assert!(ai.check("openai", false).is_none(), "still running");
        let after = ai.apply(
            LinkEvent::Refused("Who receives your data has changed.".into()),
            ("", ""),
        );
        assert_eq!(after.send, [("providers.list", json!({}))]);
        assert!(ai.apply(LinkEvent::Refused("again".into()), ("", "")).send.is_empty());
        let v = ai.view(&BTreeSet::new());
        assert_eq!((v.problem.as_deref(), v.checking.len()), (Some("again"), 0));
        ai.withdraw("openai");
        assert!(ai.view(&BTreeSet::new()).problem.is_none());
    }

    #[test]
    fn a_finished_download_becomes_the_model() {
        let ai = Ai::memory();
        assert_eq!(
            ai.download("q", 3.0),
            ("ollama.pull", json!({"model": "q", "agreed_gb": 3.0}))
        );
        assert!(ai.downloading());
        let done = OllamaProgress {
            model: "q".into(),
            state: "done".into(),
            doing: String::new(),
            share: Some(1.0),
        };
        let after = ai.apply(LinkEvent::Progress(done), ("", ""));
        assert_eq!(after.send[0].1, json!({"id": "ollama", "enabled": true, "model": "q"}));
        assert!(!ai.downloading());
    }

    #[test]
    fn the_yes_goes_out_word_for_word_and_changes_are_checked() {
        let ai = Ai::memory();
        assert_eq!(
            ai.allow("openai", "OpenAI, through host"),
            (
                "providers.consent",
                json!({"id": "openai", "receiver": "OpenAI, through host", "accept": true})
            )
        );
        assert_eq!(ai.withdraw("openai").1, json!({"id": "openai", "accept": false}));
        assert_eq!(
            ai.change(json!({"id": "openai", "usd_per_day": null})).unwrap().1,
            json!({"id": "openai", "usd_per_day": null})
        );
        assert!(ai.change(json!({"id": "openai", "accepted": true})).is_err());
        assert!(ai.change(json!({"id": "evil", "enabled": true})).is_err());
    }

    #[test]
    fn the_last_list_is_kept_for_the_next_start() {
        let dir = std::env::temp_dir().join(format!("openpa-ai-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        Ai::open(&dir).apply(LinkEvent::State(list(&[route("gemini", true, true)])), ("", ""));
        assert_eq!(Ai::open(&dir).wanted(), BTreeSet::from(["GEMINI_API_KEY"]));
        std::fs::write(dir.join("ai-list.json"), "{").unwrap();
        assert!(Ai::open(&dir).wanted().is_empty());
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn every_known_key_can_be_stored() {
        assert!(KNOWN.iter().filter_map(|i| i.key).all(|k| KEY_NAMES.contains(&k)));
    }
}
