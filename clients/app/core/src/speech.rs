//! Spoken replies. Off by default (answers are written on screen); when on,
//! what the agent says is read aloud, and Esc twice, Stop or the talk key
//! stops it at once. The engine sits behind a trait: a fake for tests, WinRT
//! speech through the `tts` crate on Windows.

use std::sync::{Arc, Mutex};

pub const MAX_SPOKEN_CHARS: usize = 1000;

pub trait Speaker: Send {
    /// Read `text` aloud, replacing anything being spoken. `rate` is 0.1 to 1.0 (0.5 = normal).
    fn speak(&mut self, text: &str, rate: f64) -> Result<(), String>;
    /// Stop at once. Safe to repeat.
    fn stop(&mut self);
}

/// What may be spoken: one plain line, control characters and URLs left out, capped.
pub fn speakable(text: &str) -> Option<String> {
    let words: Vec<&str> = text
        .split_whitespace()
        .filter(|w| !(w.starts_with("http://") || w.starts_with("https://")))
        .collect();
    let line: String = words
        .join(" ")
        .chars()
        .filter(|c| !c.is_control())
        .take(MAX_SPOKEN_CHARS)
        .collect();
    let line = line.trim().to_string();
    (!line.is_empty()).then_some(line)
}

/// Records what it was asked to say.
#[derive(Clone, Default)]
pub struct FakeSpeaker {
    pub said: Arc<Mutex<Vec<(String, f64)>>>,
    pub stops: Arc<Mutex<usize>>,
}

impl Speaker for FakeSpeaker {
    fn speak(&mut self, text: &str, rate: f64) -> Result<(), String> {
        self.said.lock().unwrap().push((text.to_string(), rate));
        Ok(())
    }
    fn stop(&mut self) {
        *self.stops.lock().unwrap() += 1;
    }
}

/// Where the app has no speech engine (macOS development builds).
#[cfg(not(windows))]
struct NoSpeaker;

#[cfg(not(windows))]
impl Speaker for NoSpeaker {
    fn speak(&mut self, _text: &str, _rate: f64) -> Result<(), String> {
        Err("spoken replies work on Windows only".into())
    }
    fn stop(&mut self) {}
}

/// The platform's speaker.
pub fn system_speaker() -> Box<dyn Speaker> {
    #[cfg(windows)]
    {
        Box::new(winrt::WinSpeaker::new())
    }
    #[cfg(not(windows))]
    {
        Box::new(NoSpeaker)
    }
}

/// Windows (WinRT speech through `tts`). Unverified: type-checked only.
#[cfg(windows)]
mod winrt {
    use super::Speaker;

    pub struct WinSpeaker(Option<tts::Tts>);

    impl WinSpeaker {
        pub fn new() -> Self {
            WinSpeaker(tts::Tts::default().ok())
        }
    }

    impl Speaker for WinSpeaker {
        fn speak(&mut self, text: &str, rate: f64) -> Result<(), String> {
            let t = self.0.as_mut().ok_or("no speech engine")?;
            let (min, max, normal) = (t.min_rate(), t.max_rate(), t.normal_rate());
            let r = rate.clamp(0.1, 1.0) as f32;
            // 0.5 is normal; below and above scale toward the engine's limits.
            let target = if r <= 0.5 {
                min + (normal - min) * (r / 0.5)
            } else {
                normal + (max - normal) * ((r - 0.5) / 0.5)
            };
            let _ = t.set_rate(target);
            t.speak(text, true).map(|_| ()).map_err(|e| e.to_string())
        }
        fn stop(&mut self) {
            if let Some(t) = self.0.as_mut() {
                let _ = t.stop();
            }
        }
    }
}

/// Reads the agent's replies aloud when turned on; the bridge calls `said`
/// and `stop` through its event sink.
pub struct Voice {
    speaker: Mutex<Box<dyn Speaker>>,
}

impl Voice {
    pub fn new(speaker: Box<dyn Speaker>) -> Self {
        Voice {
            speaker: Mutex::new(speaker),
        }
    }
    /// Speak `text` if `on`. Returns an error line to show, never a panic.
    pub fn said(&self, on: bool, rate: f64, text: &str) -> Result<(), String> {
        if !on {
            return Ok(());
        }
        match speakable(text) {
            Some(t) => self.speaker.lock().unwrap().speak(&t, rate),
            None => Ok(()),
        }
    }
    pub fn stop(&self) {
        self.speaker.lock().unwrap().stop();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_plain_text_is_spoken() {
        assert_eq!(
            speakable("  Opened\nthe   settings \u{7}  ").as_deref(),
            Some("Opened the settings")
        );
        assert_eq!(speakable("see https://example.com/x now").as_deref(), Some("see now"));
        assert_eq!(speakable("   \n"), None);
        assert_eq!(speakable(&"a".repeat(5000)).unwrap().chars().count(), MAX_SPOKEN_CHARS);
    }

    #[test]
    fn nothing_is_spoken_while_voice_is_off() {
        let fake = FakeSpeaker::default();
        let v = Voice::new(Box::new(fake.clone()));
        v.said(false, 0.5, "hello").unwrap();
        assert!(fake.said.lock().unwrap().is_empty());
        v.said(true, 0.7, "hello").unwrap();
        assert_eq!(fake.said.lock().unwrap().as_slice(), [("hello".to_string(), 0.7)]);
        v.stop();
        assert_eq!(*fake.stops.lock().unwrap(), 1);
    }
}
