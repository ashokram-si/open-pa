//! The brain's answers about the user's AI list (`providers.*`, `ollama.*`;
//! protocol/README.md, "AI providers"). None of them ever holds a key.

use serde::{Deserialize, Serialize};

/// One AI of the user's list, in the user's order.
#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct AiRoute {
    pub id: String,
    /// Who gets the screen: shown word for word, and sent back unchanged with the yes.
    pub receiver: String,
    /// local, signed_in, free or paid.
    pub kind: String,
    pub enabled: bool,
    pub ready: bool,
    pub status: String,
    pub accepted: bool,
    pub leaves_computer: bool,
    pub model: String,
    pub vision: bool,
    pub needs_key: bool,
    pub has_key: bool,
    pub requests_today: u64,
    pub requests_per_day: Option<u64>,
    pub usd_today: f64,
    pub usd_per_day: Option<f64>,
    pub usd_in: Option<f64>,
    pub usd_out: Option<f64>,
    /// user, list, or None: the price is not known.
    pub price_from: Option<String>,
    pub base_url: Option<String>,
    pub tier: Option<String>,
    pub region_ok: bool,
    /// Its free models may keep and train on what is sent. None: not a choice here.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub training: Option<bool>,
    pub warning: String,
}

/// A hosted voice service. A yes for the screen is not a yes for the voice.
#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct AiVoice {
    pub id: String,
    /// speech or live.
    pub job: String,
    pub receiver: String,
    pub accepted: bool,
    pub in_use: bool,
    pub key_env: Option<String>,
    pub requests_today: u64,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct ProvidersState {
    /// This brain asks the list (it was started with `routes:`).
    pub active: bool,
    pub routes: Vec<AiRoute>,
    pub voice: Vec<AiVoice>,
    pub usual_requests: u64,
    pub spending_unknown: bool,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct OllamaModel {
    pub name: String,
    pub size_gb: f64,
    pub vision: bool,
    pub fits: bool,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct OllamaSuggestion {
    pub name: String,
    pub size_gb: f64,
    pub installed: bool,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct ProvidersChecked {
    pub id: String,
    pub status: String,
    pub message: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub memory_gb: Option<f64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub models: Option<Vec<OllamaModel>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub suggested: Option<OllamaSuggestion>,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct ProvidersNotice {
    pub code: String,
    pub message: String,
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct OllamaProgress {
    pub model: String,
    /// downloading, done, failed or cancelled.
    pub state: String,
    pub doing: String,
    pub share: Option<f64>,
}
