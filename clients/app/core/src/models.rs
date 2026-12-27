//! The speech models and languages the app offers. The AIs are the user's own
//! list ([`crate::ai`]).

/// A `--fake` run's scripted model never acts: a dry run or Guide only.
pub fn effective_mode(fake: bool, requested: &str) -> &str {
    if fake && requested != "guide" {
        "dry-run"
    } else {
        requested
    }
}

/// On-device speech models the brain can download (`openpa speech-model`).
pub const SPEECH_MODELS: [&str; 4] = ["parakeet:v3", "canary:180m-flash", "whisper:small", "whisper:turbo"];
/// Download sizes in MB, in the order of [`SPEECH_MODELS`] (`MODELS` in
/// src/openpa/audio/local_speech.py; tests/test_local_speech.py compares them).
pub const SPEECH_MODELS_MB: [u32; 4] = [670, 582, 250, 1086];
pub const DEFAULT_SPEECH_MODEL: &str = "parakeet:v3";
/// Speech-to-text on a Whisper server on this computer (loopback only).
pub const WHISPER_LOCAL: &str = "whisper-local";
pub const WHISPER_LOCAL_URL: &str = "http://127.0.0.1:8178/v1";

/// Whisper language codes offered in Settings (empty = detect).
pub const STT_LANGUAGES: [&str; 13] = [
    "", "en", "nl", "es", "fr", "de", "pt", "ar", "hi", "zh", "ja", "ko", "ru",
];

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_scripted_model_never_acts() {
        assert_eq!(effective_mode(true, "background"), "dry-run");
        assert_eq!(effective_mode(true, "guide"), "guide");
        assert_eq!(effective_mode(false, "background"), "background");
    }
}
