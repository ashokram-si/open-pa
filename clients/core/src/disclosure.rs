//! Which hosted services the brain sends the screen, text or audio to, read
//! from its `session.created` (provider, decider, stt), so the client says it
//! at the start of every run, as the Mac app's disclosure does. A brain can
//! use a company because its key is in the shell it was started from; this
//! line is where the user sees that.
//!
//! Same rule as the app (`Disclosure.recipient`): offline checks, push to
//! talk turned off and speech-to-text on this computer send nothing; a
//! self-hosted server (Ollama, LM Studio, vLLM, Nemotron, OpenAI-compatible)
//! is named only when its address is not loopback. Unlike the app, a vendor
//! this list does not know is named by its own id rather than left out.

use std::net::IpAddr;

use crate::protocol::SessionCreated;

/// Specs that send nothing anywhere, including the speech models the brain
/// runs itself (audio/local_speech.py).
const OFFLINE: &[&str] = &[
    "local",
    "heuristic",
    "none",
    "fake",
    "off",
    "whisper-local",
    "parakeet",
    "canary",
    "whisper",
];

/// The planner of a brain that asks its user's AI list, when that list is not
/// ours to know: it may be any company its owner allowed.
const OTHER_LIST: &str = "the AI services allowed in that brain's own list";

const OWN_LIST: &str = "the AIs you allowed in your list";

/// Whether the brain this launch started asks the user's own AI list. Each
/// company in it got the user's yes by name, and the brain checks that yes
/// before every request, so the planner is not one more receiver to ask about.
/// The safety check and speech-to-text it reports still are.
fn own_list(created: &SessionCreated, verified: bool) -> bool {
    verified && created.provider.as_deref().map(str::trim) == Some("routes:")
}

fn company(vendor: &str) -> Option<&'static str> {
    Some(match vendor {
        "openrouter" => "OpenRouter",
        "openai" | "openai-responses" | "openai-realtime" | "realtime" | "openai-decisions" | "decisions"
        | "chatgpt" | "codex" => "OpenAI",
        "anthropic" | "claude" => "Anthropic",
        "gemini" | "google" | "gemini-live" | "gemini-duplex" | "gemini-decision" | "gemini-computer-use" => "Google",
        "deepseek" => "DeepSeek",
        "dashscope" | "qwen" | "qwen-omni" => "Alibaba Cloud",
        "vercel" => "Vercel",
        "groq" => "Groq",
        "jev" | "typesafe" => "TypeSafe",
        _ => return None,
    })
}

/// The company behind a routed model id (`google/gemini-3.1-flash-lite`).
fn model_company(model: &str) -> Option<&'static str> {
    let (prefix, _) = model.split_once('/')?;
    Some(match prefix.to_ascii_lowercase().as_str() {
        "google" => "Google",
        "openai" => "OpenAI",
        "anthropic" => "Anthropic",
        "meta-llama" | "meta" => "Meta",
        "mistralai" | "mistral" => "Mistral",
        "qwen" => "Alibaba Cloud",
        "x-ai" | "xai" => "xAI",
        "deepseek" => "DeepSeek",
        "moonshotai" => "Moonshot AI",
        "z-ai" => "Zhipu AI",
        "amazon" => "Amazon",
        "microsoft" => "Microsoft",
        "cohere" => "Cohere",
        _ => return None,
    })
}

fn self_hosted(vendor: &str) -> Option<&'static str> {
    Some(match vendor {
        "ollama" => "Ollama",
        "lmstudio" => "LM Studio",
        "vllm" => "vLLM",
        "nemotron" => "Nemotron",
        "openai-compatible" => "OpenAI-compatible",
        _ => return None,
    })
}

/// The host of `url`, without scheme, credentials, port or IPv6 brackets.
fn host(url: &str) -> &str {
    let rest = url.split_once("://").map_or(url, |(_, r)| r);
    let authority = rest.split(['/', '?', '#']).next().unwrap_or("");
    let authority = authority.rsplit_once('@').map_or(authority, |(_, a)| a);
    if let Some(v6) = authority.strip_prefix('[') {
        return v6.split(']').next().unwrap_or("");
    }
    authority.split(':').next().unwrap_or("")
}

fn is_loopback(host: &str) -> bool {
    host.eq_ignore_ascii_case("localhost") || host.parse::<IpAddr>().is_ok_and(|ip| ip.is_loopback())
}

/// Who `spec` sends data to; None when it stays on this computer.
/// `base_url`: a self-hosted vendor's address as the brain reads it (None:
/// not known here).
pub fn recipient(spec: &str, base_url: &dyn Fn(&str) -> Option<String>) -> Option<String> {
    let spec = spec.trim();
    if spec.is_empty() {
        return None;
    }
    let (vendor, rest) = spec.split_once(':').unwrap_or((spec, ""));
    let vendor = vendor.trim().to_ascii_lowercase();
    let rest = rest.trim();
    if OFFLINE.contains(&vendor.as_str()) {
        return None;
    }
    if vendor == "routes" {
        return Some(OTHER_LIST.into());
    }
    if vendor == "structured" {
        return recipient(rest, base_url); // structured:<provider spec>
    }
    if (vendor == "jev" || vendor == "typesafe") && rest.to_ascii_lowercase().starts_with("openrouter:") {
        return Some("OpenRouter".into());
    }
    if let Some(label) = self_hosted(&vendor) {
        return match base_url(&vendor).filter(|u| !u.trim().is_empty()) {
            Some(url) if is_loopback(host(url.trim())) => None,
            Some(url) => Some(format!("the {label} server at {}", host(url.trim()))),
            // Ollama, LM Studio, vLLM and Nemotron default to this computer.
            None if vendor != "openai-compatible" => None,
            None => Some(format!("the {label} server set in the brain's config")),
        };
    }
    let Some(company) = company(&vendor) else {
        return Some(vendor); // unknown here: say what the brain said
    };
    match model_company(rest) {
        Some(routed) if routed != company => Some(format!("{company} ({routed} model)")),
        _ => Some(company.into()),
    }
}

/// The self-hosted server of `spec` when no address for it is known here.
fn unplaced(spec: &str, base_url: &dyn Fn(&str) -> Option<String>) -> Option<String> {
    let (vendor, rest) = spec.trim().split_once(':').unwrap_or((spec.trim(), ""));
    let vendor = vendor.trim().to_ascii_lowercase();
    if vendor == "structured" {
        return unplaced(rest, base_url);
    }
    let label = self_hosted(&vendor)?;
    let known = base_url(&vendor).is_some_and(|u| !u.trim().is_empty());
    (!known).then(|| format!("the {label} server set in the brain's config"))
}

/// The brain itself, when `brain_url` is not on this computer: the screen
/// goes to that machine before any model sees it.
pub fn brain_recipient(brain_url: &str) -> Option<String> {
    let host = host(brain_url.trim());
    (!host.is_empty() && !is_loopback(host)).then(|| format!("the brain at {host}"))
}

/// `OPENPA_<VENDOR>_BASE_URL` from this environment: what a brain
/// started from the same shell reads first.
pub fn env_base_url(vendor: &str) -> Option<String> {
    // Short lines: the public export renames the prefix, and rustfmt must lay
    // this out the same before and after.
    let upper = vendor.to_ascii_uppercase().replace('-', "_");
    let name = format!("OPENPA_{upper}_BASE_URL");
    std::env::var(name).ok().filter(|v| !v.is_empty())
}

/// Who receives what: each hosted service with the brain's jobs that send
/// to it, in the order planner, safety check, speech-to-text.
fn recipients_with_jobs(
    created: &SessionCreated,
    verified: bool,
    base_url: &dyn Fn(&str) -> Option<String>,
) -> Vec<(String, Vec<&'static str>)> {
    // A job the brain did not report (an older brain) may leave the computer:
    // it is named as unknown. Speech-to-text the brain keeps here is not a job.
    let stt = if created.voice_local == Some(true) {
        Some(None)
    } else {
        created.stt.as_deref().map(Some)
    };
    let jobs = [
        ("planner", created.provider.as_deref().map(Some)),
        ("safety check", created.decider.as_deref().map(Some)),
        ("speech-to-text", stt),
    ];
    let mut to: Vec<(String, Vec<&'static str>)> = Vec::new();
    for (job, spec) in jobs {
        if job == "planner" && own_list(created, verified) {
            continue;
        }
        let name = match spec {
            None => "an unknown service".to_string(),
            Some(spec) => match spec.and_then(|s| recipient(s, base_url)) {
                Some(name) => name,
                // The address is only in the brain's config, and the brain
                // says something on screen leaves its computer.
                None if job != "speech-to-text" && created.screen_local == Some(false) => {
                    match spec.and_then(|s| unplaced(s, base_url)) {
                        Some(name) => name,
                        None => continue,
                    }
                }
                None => continue,
            },
        };
        match to.iter_mut().find(|(n, _)| *n == name) {
            Some((_, js)) => js.push(job),
            None => to.push((name, vec![job])),
        }
    }
    to
}

/// The hosted services the brain sends to, as the consent step names them.
/// Empty when everything stays on this computer, or goes only to the AIs of the
/// user's own list. `verified`: the brain proved it is the one this launch started.
pub fn recipients(created: &SessionCreated, verified: bool, base_url: &dyn Fn(&str) -> Option<String>) -> Vec<String> {
    recipients_with_jobs(created, verified, base_url)
        .into_iter()
        .map(|(name, _)| name)
        .collect()
}

/// One line for the start of a run: who receives what.
pub fn line(created: &SessionCreated, verified: bool, base_url: &dyn Fn(&str) -> Option<String>) -> String {
    let own = own_list(created, verified);
    let to = recipients_with_jobs(created, verified, base_url);
    if to.is_empty() && own {
        return format!("hosted services: {OWN_LIST}, and no other");
    }
    if to.is_empty() {
        return "hosted services: none, the brain's planner, safety check and speech-to-text stay on this computer"
            .into();
    }
    let mut parts: Vec<String> = to.iter().map(|(n, js)| format!("{n} ({})", js.join(", "))).collect();
    if own {
        parts.insert(0, format!("{OWN_LIST} (planner)"));
    }
    format!(
        "hosted services the brain sends screen, text or audio to: {}",
        parts.join("; ")
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    fn none(_: &str) -> Option<String> {
        None
    }

    fn created(provider: &str, decider: &str, stt: &str, voice_local: bool) -> SessionCreated {
        SessionCreated {
            undo: None,
            session: "s".into(),
            brain: "openpa/0.2".into(),
            missing_key_env: None,
            provider: Some(provider.into()),
            decider: Some(decider.into()),
            stt: Some(stt.into()),
            voice_local: Some(voice_local),
            screen_local: Some(self::recipient(provider, &none).is_none() && self::recipient(decider, &none).is_none()),
            owner_proof: None,
        }
    }

    #[test]
    fn a_key_in_the_shell_shows_up_as_a_named_company() {
        let c = created(
            "anthropic:claude-sonnet-5",
            "openai:gpt-6-luna",
            "openai:gpt-4o-mini-transcribe",
            false,
        );
        assert_eq!(
            line(&c, false, &none),
            "hosted services the brain sends screen, text or audio to: Anthropic (planner); \
             OpenAI (safety check, speech-to-text)"
        );
    }

    /// freefall 1778.
    #[test]
    fn every_gemini_service_is_google() {
        for spec in ["gemini-decision:gemini-decision-2", "gemini-duplex:x", "gemini-live"] {
            assert_eq!(recipient(spec, &none).as_deref(), Some("Google"), "{spec}");
        }
    }

    /// freefall 2286: the address is only in the brain's config, and the brain
    /// says the screen leaves this computer.
    #[test]
    fn a_server_the_brain_places_elsewhere_is_named() {
        let mut c = created("ollama:qwen2.5vl:7b", "local", "off", false);
        assert!(recipients(&c, false, &none).is_empty());
        c.screen_local = Some(false);
        assert_eq!(
            recipients(&c, false, &none),
            ["the Ollama server set in the brain's config"]
        );
        c.decider = Some("openai:gpt-6-luna".into());
        c.provider = Some("lmstudio:m".into());
        assert_eq!(recipients(&c, false, &none).len(), 2);
    }

    #[test]
    fn recipients_are_the_companies_the_line_names() {
        let c = created(
            "anthropic:claude-sonnet-5",
            "openai:gpt-6-luna",
            "openai:gpt-4o-mini-transcribe",
            false,
        );
        assert_eq!(recipients(&c, false, &none), ["Anthropic", "OpenAI"]);
        let local = created("ollama:qwen2.5vl:7b", "local", "off", false);
        assert!(recipients(&local, false, &none).is_empty());
    }

    #[test]
    fn the_users_own_list_is_not_one_more_company_to_ask_about() {
        let mut c = created("routes:", "local", "parakeet:v3", true);
        assert!(recipients(&c, true, &none).is_empty());
        // Also when the brain says that something on the list is hosted.
        c.screen_local = Some(false);
        assert!(recipients(&c, true, &none).is_empty());
        assert_eq!(
            line(&c, true, &none),
            "hosted services: the AIs you allowed in your list, and no other"
        );
        // A hosted check or speech service is still asked about.
        let c = created("routes:", "openai:gpt-6-luna", "parakeet:v3", true);
        assert_eq!(recipients(&c, true, &none), ["OpenAI"]);
        assert!(line(&c, true, &none).contains("the AIs you allowed in your list (planner); OpenAI (safety check)"));
        // Someone else's brain: its list is not this user's yes.
        assert_eq!(
            recipients(&c, false, &none),
            ["the AI services allowed in that brain's own list", "OpenAI"]
        );
        // A brain of ours that was told to use one company names it.
        let c = created("openai:gpt-6-luna", "local", "off", true);
        assert_eq!(recipients(&c, true, &none), ["OpenAI"]);
    }

    #[test]
    fn an_older_brain_that_does_not_say_is_named_as_unknown() {
        let mut old = created("ollama:qwen2.5vl:7b", "local", "", false);
        old.stt = None;
        old.voice_local = None;
        assert_eq!(
            line(&old, false, &none),
            "hosted services the brain sends screen, text or audio to: an unknown service (speech-to-text)"
        );
        old.voice_local = Some(true);
        assert!(line(&old, false, &none).starts_with("hosted services: none"));
    }

    #[test]
    fn offline_jobs_and_local_voice_are_not_named() {
        let c = created("ollama:qwen2.5vl:7b", "local", "openai:gpt-4o-mini-transcribe", true);
        assert_eq!(
            line(&c, false, &none),
            "hosted services: none, the brain's planner, safety check and speech-to-text stay on this computer"
        );
        let off = created("openrouter:google/gemini-3.1-flash-lite", "local", "off", false);
        assert_eq!(
            line(&off, false, &none),
            "hosted services the brain sends screen, text or audio to: OpenRouter (Google model) (planner)"
        );
    }

    #[test]
    fn specs_name_their_company_like_the_app() {
        assert_eq!(recipient("openai:gpt-6-luna", &none).as_deref(), Some("OpenAI"));
        assert_eq!(
            recipient("structured:openrouter:google/gemini-2.5-flash", &none).as_deref(),
            Some("OpenRouter (Google model)")
        );
        assert_eq!(
            recipient("jev:openrouter:typesafe/jev-1.14", &none).as_deref(),
            Some("OpenRouter")
        );
        assert_eq!(recipient("jev", &none).as_deref(), Some("TypeSafe"));
        assert_eq!(recipient("groq:whisper-large-v3", &none).as_deref(), Some("Groq"));
        assert_eq!(recipient("whisper-local", &none), None);
        for local in ["parakeet:v3", "canary:180m-flash", "whisper:small", "off"] {
            assert_eq!(recipient(local, &none), None, "{local}");
        }
        assert_eq!(recipient("someco:model", &none).as_deref(), Some("someco"));
    }

    #[test]
    fn self_hosted_servers_are_named_only_off_this_computer() {
        let lan = |_: &str| Some("http://gpu-box.lan:8000/v1".to_string());
        let lo = |_: &str| Some("http://127.0.0.1:11434".to_string());
        let v6 = |_: &str| Some("http://[::1]:8000/v1".to_string());
        assert_eq!(recipient("nemotron", &none), None);
        assert_eq!(recipient("ollama:qwen2.5vl:7b", &lo), None);
        assert_eq!(recipient("vllm:x", &v6), None);
        assert_eq!(
            recipient("nemotron", &lan).as_deref(),
            Some("the Nemotron server at gpu-box.lan")
        );
        assert_eq!(
            recipient("openai-compatible:x", &none).as_deref(),
            Some("the OpenAI-compatible server set in the brain's config")
        );
    }

    #[test]
    fn a_brain_on_another_machine_is_a_recipient() {
        assert_eq!(
            brain_recipient("ws://gpu-box.lan:8765/v1/session").as_deref(),
            Some("the brain at gpu-box.lan")
        );
        assert_eq!(brain_recipient("ws://127.0.0.1:8765/v1/session"), None);
        assert_eq!(brain_recipient("ws://[::1]:8765/v1/session"), None);
        assert_eq!(brain_recipient("ws://localhost:8765/v1/session"), None);
    }
}
